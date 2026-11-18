#!/usr/bin/env python3
"""Prepare and audit an isolated 27-student cloud load run; never write production.

Run public actions as root on the deployed Linux server. No action issues HTTP
requests or changes Nginx. A verified full backup is mandatory before cloning.
The cloned database is retained by cleanup. Diagnostics never expose credentials,
student identities, answers, SQL, environment contents, or subprocess output.
"""
from __future__ import annotations

import argparse
import contextlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import socket
import subprocess
import sys
import time
from uuid import UUID, uuid4

BASE = Path('/opt/qingjuan')
DATA = Path('/var/lib/qingjuan')
CONFIG = Path('/etc/qingjuan/backend.env')
WEBSITE = Path('/var/lib/personal-notebook')
STATE_ROOT = Path('/root/.cache/qingjuan-loadtest')
RUNTIME_ROOT = Path('/var/lib/qingjuan-load')
CONTAINER = 'qingjuan-database-postgres-1'
ADMIN = 'qingjuan_admin'
PROD = 'qingjuan'
DB_PATTERN = re.compile(r'^qingjuan_verify_load_[a-z0-9_]{8,40}$')
OBJECTIVE = {'single', 'multiple', 'judge'}
KINDS = ['single', 'multiple', 'judge', 'blank', 'essay']


class LoadError(RuntimeError):
    """Only fixed, non-sensitive diagnostic labels are allowed."""


def require(condition, label):
    if not condition:
        raise LoadError(label)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def write_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + '\n')
    temporary.chmod(0o600)
    os.replace(temporary, path)


def run(command, *, input=None, stdin=None, env=None, timeout=900):
    result = subprocess.run([str(x) for x in command], input=input, stdin=stdin,
                            capture_output=True, text=isinstance(input, str), env=env,
                            timeout=timeout)
    require(result.returncode == 0, 'Private subprocess failed; no diagnostics disclosed')
    return result.stdout


def sql(statement, database=PROD):
    require(database == PROD or database == 'postgres' or DB_PATTERN.fullmatch(database),
            'Database boundary rejected')
    return run(['docker', 'exec', '-i', CONTAINER, 'psql', '-X', '-q', '-A', '-t',
                '-v', 'ON_ERROR_STOP=1', '-U', ADMIN, '-d', database], input=statement).strip()


def query_json(statement, database=PROD):
    return json.loads(sql("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\n"
                          "SET LOCAL TIME ZONE 'UTC'; SET LOCAL DateStyle='ISO, YMD';\n"
                          + statement + '\nCOMMIT;', database))


def clone_guard(database):
    require(DB_PATTERN.fullmatch(database) is not None and database != PROD,
            'Clone name guard rejected')
    require(sql('SELECT current_database();', database) == database,
            'Connected clone identity differs')


def tree_hash(root):
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), 'Baseline directory is missing or unsafe')
    result = []
    for path in sorted(root.rglob('*')):
        require(not path.is_symlink(), 'Baseline cannot follow symbolic links')
        if path.is_file():
            result.append({'key':path.relative_to(root).as_posix(),
                           'bytes':path.stat().st_size,'sha256':digest(path)})
        else:
            require(path.is_dir(), 'Unsupported baseline entry')
    return result


def business_hash(database=PROD):
    tables = query_json("SELECT jsonb_agg(tablename ORDER BY tablename) FROM pg_tables WHERE schemaname='public';", database)
    require(len(tables) == 14 and all(re.fullmatch(r'[a-z_]+', x) for x in tables),
            'Unexpected public business table set')
    parts = ["SELECT '" + table + "' AS name,count(*) AS count,"
             "encode(sha256(convert_to(coalesce(jsonb_agg(to_jsonb(t) ORDER BY "
             "to_jsonb(t)::text COLLATE \"C\")::text,'[]'),'UTF8')),'hex') AS sha256 "
             "FROM public." + table + ' t' for table in tables]
    return query_json("SELECT jsonb_build_object('tables',(SELECT jsonb_object_agg(name,"
                      "jsonb_build_object('count',count,'sha256',sha256) ORDER BY name) FROM ("
                      + ' UNION ALL '.join(parts) + ") h),'migrations',"
                      "(SELECT jsonb_agg(jsonb_build_object('version',version,'checksum',checksum) "
                      "ORDER BY version) FROM infra.schema_migrations));", database)


def preservation_baseline():
    return {'business':business_hash(), 'media':tree_hash(DATA/'media'),
            'recognitions':tree_hash(DATA/'recognitions'), 'websiteFiles':tree_hash(WEBSITE),
            'release':str((BASE/'current').resolve(strict=True)),
            'websiteRelease':str(Path('/opt/personal-notebook/current').resolve(strict=True)),
            'productionEnvSha256':digest(CONFIG),
            'productionServiceSha256':digest('/etc/systemd/system/qingjuan.service')}


def load_state(path):
    path = Path(path).resolve(strict=True)
    require(path.is_relative_to(STATE_ROOT.resolve()), 'State file is outside private run directory')
    state = json.loads(path.read_text())
    require(DB_PATTERN.fullmatch(state['database']) is not None, 'Invalid recorded clone database')
    require(re.fullmatch(r'qingjuan-load-[a-z0-9_-]+\.service', state['service']) is not None,
            'Invalid recorded temporary service')
    require(Path(state['runtime']).resolve().is_relative_to(RUNTIME_ROOT.resolve()),
            'Temporary runtime is outside its root')
    return state, path


def read_environment(path):
    values = {}
    for line in Path(path).read_text().splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        key, value = line.split('=', 1)
        values[key] = json.loads(value) if value.startswith('"') else value
    return values


def private_copy(source, target, actor):
    tree_hash(source)  # Reject links before copying any bytes.
    shutil.copytree(source, target)
    for path in [target, *target.rglob('*')]:
        os.chown(path, actor.pw_uid, actor.pw_gid)
        path.chmod(0o700 if path.is_dir() else 0o600)


def verified_backup(args, state_dir):
    if args.backup_receipt:
        receipt = json.loads(args.backup_receipt.read_text())
    else:
        require(args.backup_script is not None and args.backup_script.is_file(),
                'A full backup receipt or reviewed backup script is required')
        receipt = json.loads(run([sys.executable, args.backup_script]).decode())
    archive = Path(receipt['backup'])
    require(archive.is_file() and not archive.is_symlink() and archive.stat().st_size > 0,
            'Full backup archive is unavailable')
    require(digest(archive) == receipt['sha256'], 'Full backup hash differs')
    write_json(state_dir/'backup-receipt.json', receipt)
    return receipt


def prepare(args):
    run_id = args.run_id or datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + uuid4().hex[:8]
    require(re.fullmatch(r'[A-Za-z0-9_-]{8,40}', run_id) is not None, 'Invalid run identifier')
    suffix = args.token or run_id.lower().replace('-','')
    require(re.fullmatch(r'[a-z0-9_]{8,40}',suffix) is not None,'Invalid database token')
    database = 'qingjuan_verify_load_' + suffix
    require(DB_PATTERN.fullmatch(database) is not None, 'Invalid generated clone name')
    state_dir = STATE_ROOT/suffix
    require(not state_dir.is_symlink(),'Private run directory must not be a link')
    state_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    state_dir.chmod(0o700)
    require(not any((state_dir/name).exists() for name in ('state.json','fixture.json','production-clone.dump','backend.env')),
            'A prepared or partial run already exists; review its retained state first')
    backup = verified_backup(args, state_dir)
    release = (BASE/'current').resolve(strict=True)
    require(release.is_relative_to((BASE/'releases').resolve(strict=True)), 'Unexpected production release pointer')
    runtime = RUNTIME_ROOT/suffix
    require(not runtime.exists(), 'Temporary runtime already exists')
    prefix = args.public_prefix or '/qingjuan/__loadtest_' + suffix
    require(re.fullmatch(r'(?:/[A-Za-z0-9_-]+)+',prefix) is not None,'Invalid temporary public prefix')
    require(prefix.startswith('/qingjuan/__loadtest_'),'Temporary prefix must use the load-test namespace')
    origin = args.public_origin.rstrip('/')
    require(re.fullmatch(r'https://[A-Za-z0-9.-]+', origin) is not None, 'HTTPS origin is required')
    require(1024 <= args.port <= 65535 and args.port not in {18080,18081}, 'Unsafe temporary service port')
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', args.port))
    state = {'formatVersion':1,'runId':run_id,'database':database,
             'release':str(release),'runtime':str(runtime),'publicOrigin':origin,
             'publicPrefix':prefix,'apiBaseUrl':origin+prefix+'/api/v1','port':args.port,
             'service':'qingjuan-load-'+suffix+'.service','backup':backup,
             'manualTimeLimitMinutes':args.manual_minutes,'createdAtUtc':datetime.now(timezone.utc).isoformat(),
             'phase':'backed-up','stateDir':str(state_dir)}
    state_path = state_dir/'state.json'
    write_json(state_path, state)
    baseline = preservation_baseline()
    write_json(state_dir/'production-before.json', baseline)
    dump = state_dir/'production-clone.dump'
    with dump.open('xb') as output:
        dump.chmod(0o600)
        result = subprocess.run(['docker','exec',CONTAINER,'pg_dump','-U',ADMIN,'-d',PROD,'-Fc','--no-password'],
                                stdout=output,stderr=subprocess.PIPE,timeout=900)
    require(result.returncode==0 and dump.read_bytes()[:5]==b'PGDMP', 'Clone snapshot failed')
    exists = sql("SELECT count(*) FROM pg_database WHERE datname='"+database+"';", 'postgres')
    require(exists=='0','Clone database already exists')
    sql('CREATE DATABASE '+database+';', 'postgres')
    clone_guard(database)
    with dump.open('rb') as source:
        run(['docker','exec','-i',CONTAINER,'pg_restore','--exit-on-error','--single-transaction',
             '--no-owner','--no-privileges','-U',ADMIN,'-d',database],stdin=source)
    require(business_hash(database)==baseline['business'], 'Clone business data differs from baseline')
    manager_path = BASE/'management/database/manage.py'
    spec = importlib.util.spec_from_file_location('qingjuan_load_manager', manager_path)
    manager = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(manager)
    clone_guard(database)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        manager.migrate(database)
    clone_guard(database)
    sql("UPDATE auth.sessions SET revoked_at=greatest(clock_timestamp(),created_at),revoked_reason='restored' WHERE revoked_at IS NULL;", database)
    actor = pwd.getpwnam('qingjuan')
    RUNTIME_ROOT.mkdir(mode=0o755, exist_ok=True)
    RUNTIME_ROOT.chmod(0o755)
    runtime.mkdir(mode=0o755)
    runtime.chmod(0o755)
    private_copy(DATA/'media', runtime/'media', actor)
    private_copy(DATA/'recognitions', runtime/'recognitions', actor)
    production_env = read_environment(CONFIG)
    require(production_env.get('QINGJUAN_DB_NAME')==PROD and production_env.get('QINGJUAN_APP_PASSWORD'),
            'Production database configuration is not the expected deployment form')
    environment = {key:production_env[key] for key in ('QINGJUAN_DB_HOST','QINGJUAN_DB_PORT','QINGJUAN_APP_PASSWORD')}
    environment.update({'QINGJUAN_DATABASE_URL':'','QINGJUAN_DB_NAME':database,
        'QINGJUAN_ALLOWED_ORIGINS':origin,'QINGJUAN_COOKIE_SECURE':'true','QINGJUAN_EXTERNAL_PATH_PREFIX':prefix,
        'QINGJUAN_RATE_IP_LIMIT':'150','QINGJUAN_RATE_ACCOUNT_LIMIT':'5','QINGJUAN_RATE_WINDOW_SECONDS':'300',
        'QINGJUAN_MEDIA_ROOT':str(runtime/'media'),'QINGJUAN_RECOGNITION_ROOT':str(runtime/'recognitions'),
        'QINGJUAN_KNOWLEDGE_MAINTAINER_IDS':'','QINGJUAN_AUTO_SUBMIT_ENABLED':'true',
        'QINGJUAN_AUTO_SUBMIT_INTERVAL_SECONDS':'5','QINGJUAN_AUTO_SUBMIT_BATCH_SIZE':'50',
        'QINGJUAN_RECOGNITION_ENABLED':'false','QINGJUAN_AI_API_KEY':'','PYTHONDONTWRITEBYTECODE':'1'})
    envfile = state_dir/'backend.env'
    envfile.write_text(''.join(key+'='+json.dumps(value)+'\n' for key,value in environment.items()))
    envfile.chmod(0o600)
    state['phase']='cloned'
    write_json(state_path,state)
    run([release/'backend/.venv/bin/python',Path(__file__).resolve(),'_seed','--state',state_path],
        env=dict(os.environ,**environment))
    state = json.loads(state_path.read_text())
    require(preservation_baseline()==baseline, 'Production or website changed during clone preparation')
    runner = runtime/'runner.py'
    runner.write_text("from dataclasses import replace\nimport sys\n"
        + 'sys.path.insert(0,'+repr(str(release/'backend'))+')\n'
        + "import uvicorn\nfrom psycopg.conninfo import conninfo_to_dict\nfrom app.config import Settings\nfrom app.main import create_app\n"
        + 'class LoadSettings(Settings):\n @property\n def cookie_name(self): return '+repr('__Host-qj_load_'+suffix)+'\n'
        + 'settings=replace(LoadSettings.from_env(),pool_min_size=1,pool_max_size=5,recognition_enabled=False,ai_api_key="")\n'
        + 'if conninfo_to_dict(settings.db_dsn).get("dbname")!='+repr(database)+': raise RuntimeError("Clone database guard rejected")\n'
        + 'uvicorn.run(create_app(settings),host="127.0.0.1",port='+str(args.port)+',workers=1,access_log=False,proxy_headers=True,forwarded_allow_ips="127.0.0.1")\n')
    runner.chmod(0o644)
    unit = Path('/etc/systemd/system')/state['service']
    require(not unit.exists(), 'Temporary service unit already exists')
    unit.write_text('[Unit]\nDescription=Isolated Qingjuan classroom load run\nAfter=docker.service\nRequires=docker.service\n'
        '[Service]\nType=simple\nUser=qingjuan\nGroup=qingjuan\nWorkingDirectory='+str(release/'backend')+'\n'
        'EnvironmentFile='+str(envfile)+'\nExecStart='+str(release/'backend/.venv/bin/python')+' '+str(runner)+'\n'
        'Restart=on-failure\nRestartSec=3\nUMask=0077\nNoNewPrivileges=true\nPrivateTmp=true\nProtectHome=true\nProtectSystem=strict\n'
        'ReadOnlyPaths='+str(runtime/'media')+' '+str(runtime/'recognitions')+'\n')
    unit.chmod(0o644)
    run(['systemctl','daemon-reload'])
    run(['systemctl','start',state['service']])
    state['phase']='service-started'
    write_json(state_path,state)
    return {'ok':True,'state':str(state_path),'fixture':str(state_dir/'fixture.json'),
            'apiBaseUrl':state['apiBaseUrl'],'port':state['port'],'service':state['service'],
            'questionCount':30,'studentCount':27,'nginxChanged':False,'productionPreserved':True}


def answer_for(run_id, slot, item, revision):
    kind, order, options = item['questionType'], item['order'], item['optionIds']
    marker = f'load:{run_id}:s{slot}:q{order}:revision{revision}'
    offset = slot+order+revision
    if kind=='single': return options[offset % len(options)]
    if kind=='multiple':
        selected={options[offset % len(options)],options[(offset+1) % len(options)]}
        return [value for value in options if value in selected]
    if kind=='judge': return 'true' if offset % 2==0 else 'false'
    if kind=='blank': return [marker+f':blank{index}' for index in range(1,item['blankCount']+1)]
    return marker


def blank_answer(item):
    return ['']*item['blankCount'] if item['questionType']=='blank' else [] if item['questionType']=='multiple' else ''


def frozen_paper(database, paper_id):
    clone_guard(database)
    return query_json("SELECT jsonb_build_object('paper',to_jsonb(p),'items',"
                      "(SELECT jsonb_agg(to_jsonb(i) ORDER BY sort_order) FROM public.paper_items i WHERE paper_id=p.id)) "
                      "FROM public.papers p WHERE p.id='"+str(UUID(paper_id))+"';",database)


def seed(args):
    state,state_path=load_state(args.state)
    clone_guard(state['database'])
    sys.path.insert(0,str(Path(state['release'])/'backend'))
    from psycopg.conninfo import conninfo_to_dict
    from app.config import Settings
    from app.db import Database
    from app.security import new_token
    from app.modules.auth import repository as auth_repo
    from app.modules.auth.service import AuthService,utcnow
    from app.modules.papers.schemas import PaperCreateRequest
    from app.modules.papers.service import PaperService
    from app.modules.tasks.schemas import PublishTaskRequest
    from app.modules.tasks.service import TaskService
    settings=Settings.from_env()
    require(conninfo_to_dict(settings.db_dsn).get('dbname')==state['database'],'Seed application database guard rejected')
    db=Database(settings);db.pool.open(wait=True)
    auth=AuthService(db,settings)
    raw,csrf=new_token(),new_token()
    try:
        with db.transaction() as connection:
            require(connection.execute('SELECT current_database() AS name').fetchone()['name']==state['database'],'Seed connection guard rejected')
            classes=connection.execute("SELECT id,managed_by FROM public.classes WHERE grade_level=5 AND class_number=1 AND status='active'").fetchall()
            require(len(classes)==1,'Expected one active class501')
            classroom=classes[0]
            actor=classroom['managed_by']
            subject=connection.execute("""SELECT cm.subject FROM public.class_members cm
                WHERE cm.class_id=%s AND cm.user_id=%s AND cm.left_at IS NULL AND cm.joined_at<=clock_timestamp()
                AND cm.subject IS NOT NULL AND EXISTS(SELECT 1 FROM public.questions q WHERE q.created_by=cm.user_id AND q.subject=cm.subject AND q.status='active')
                ORDER BY cm.subject LIMIT 1""",(classroom['id'],actor)).fetchone()
            require(subject is not None,'Manager must teach a subject with valid questions')
            subject=subject['subject']
            point=connection.execute("""SELECT l.point_id FROM public.question_knowledge_links l JOIN public.questions q ON q.id=l.question_id
                JOIN public.knowledge_nodes p ON p.id=l.point_id JOIN public.knowledge_nodes lesson ON lesson.id=p.parent_id
                JOIN public.knowledge_nodes unit ON unit.id=lesson.parent_id JOIN public.knowledge_nodes book ON book.id=unit.parent_id
                WHERE q.created_by=%s AND q.subject=%s AND q.status='active' AND p.status='active' AND lesson.status='active'
                AND unit.status='active' AND book.status='active' ORDER BY l.point_id LIMIT 1""",(actor,subject)).fetchone()
            require(point is not None,'A valid active knowledge point is required')
            medias=connection.execute('SELECT id,storage_key,size_bytes,mime_type FROM public.media_files WHERE uploaded_by=%s ORDER BY created_at,id LIMIT 6',(actor,)).fetchall()
            require(len(medias)==6 and len({row['id'] for row in medias})==6,'Six distinct existing teacher-owned real images are required')
            students=connection.execute("""SELECT u.id FROM public.users u JOIN public.class_members m ON m.user_id=u.id
                WHERE m.class_id=%s AND m.left_at IS NULL AND m.joined_at<=clock_timestamp() AND u.role='student' AND u.status='active'
                ORDER BY u.identity_number COLLATE "C",u.id""",(classroom['id'],)).fetchall()
            require(len(students)==27 and len({row['id'] for row in students})==27,'Expected exactly 27 distinct active students')
            now=utcnow()
            auth_repo.insert_session(connection,raw,csrf,actor,now,now+timedelta(minutes=30),now+timedelta(hours=1))
        media_paths=[settings.media_root/media['storage_key'] for media in medias]
        require(all(path.is_file() and path.stat().st_size==media['size_bytes'] for path,media in zip(media_paths,medias)),
                'Copied fixture image is unavailable')
        write_json(Path(state['stateDir'])/'clone-media-before.json',
                   {'media':tree_hash(settings.media_root),
                    'recognitions':tree_hash(settings.recognition_root) if settings.recognition_root.exists() else []})
        models=[]
        for index in range(30):
            order=index+1;kind=KINDS[index % 5]
            options=[{'id':letter,'content':[{'type':'text','text':'隔离测试选项'+letter}]} for letter in 'ABCD'] if kind in {'single','multiple'} else []
            content={'questionType':kind,'subject':subject,'stem':[{'type':'text','text':f'隔离负载验收第{order}题'}],
                     'options':options,'blankCount':2 if kind=='blank' else 0,'rubric':'仅用于独立验证库负载验收',
                     'knowledgePointIds':[str(point['point_id'])],
                     'referenceAnswer':{'single':'A','multiple':['A','B'],'judge':'true','blank':['参考1','参考2'],'essay':'隔离测试参考答案'}[kind]}
            if order<=6:content['stem'].append({'type':'image','mediaId':str(medias[order-1]['id']),'alt':'原题图片，隔离运行复用'})
            models.append({'paperItemId':None,'clientItemKey':f'load-{order}','sourceQuestionId':None,
                           'order':order,'score':Decimal('2'),'content':content})
        papers=PaperService(auth);tasks=TaskService(auth)
        created=papers.create(raw,csrf,PaperCreateRequest.model_validate({'title':'隔离整班负载验收 '+state['runId'],
            'subject':subject,'description':'独立verify库测试卷，不属于生产业务','items':models}))['paper']
        published={}
        for scenario,minutes in [('manual',state['manualTimeLimitMinutes']),('auto',1)]:
            paper=papers.read(raw,UUID(created['id']))
            result=tasks.publish(raw,csrf,PublishTaskRequest.model_validate({'requestId':str(uuid4()),'paperId':created['id'],
                'classIds':[str(classroom['id'])],'title':'隔离负载 '+scenario+' '+state['runId'],
                'instructions':'仅用于独立验证库负载验收','expectedPaperUpdatedAt':paper['updatedAt'],'timeLimitMinutes':minutes}))
            published[scenario]=result['task']['taskId']
        items=[]
        for item in created['items']:
            content=item['content']
            items.append({'paperItemId':item['paperItemId'],'order':item['order'],'questionType':content['questionType'],
                          'optionIds':[option['id'] for option in content['options']], 'blankCount':content['blankCount'],
                          'score':item['score'],'referenceAnswer':content['referenceAnswer'],
                          'mediaUrls':[state['apiBaseUrl']+'/media/'+str(medias[item['order']-1]['id'])+'/content'] if item['order']<=6 else []})
        with db.transaction() as connection:
            ids={scenario:{str(row['student_id']):str(row['id']) for row in connection.execute('SELECT id,student_id FROM public.task_students WHERE task_id=%s',(UUID(task_id),)).fetchall()} for scenario,task_id in published.items()}
        fixture={'schemaVersion':1,'isolated':True,'runId':state['runId'],'apiBaseUrl':state['apiBaseUrl'],
                 'manualTaskId':published['manual'],'autoTaskId':published['auto'],'studentCount':27,'questionCount':30,
                 'saveRounds':3,'autoSavedQuestionCount':5,'autoTimeLimitMinutes':1,'manualTimeLimitMinutes':state['manualTimeLimitMinutes'],
                 'fullScore':60,'items':items,
                 'students':[{'studentId':str(student['id']),'slot':slot,
                              'manualTaskStudentId':ids['manual'][str(student['id'])],
                              'autoTaskStudentId':ids['auto'][str(student['id'])]} for slot,student in enumerate(students,1)],
                 'media':[{'mediaId':str(media['id']),'sha256':digest(path),'bytes':media['size_bytes'],'mimeType':media['mime_type']}
                          for media,path in zip(medias,media_paths)],
                 'answerRules':{'marker':'load:<runId>:s<slot>:q<order>:revision<k>',
                                'single':'optionIds[(slot+order+k)%n]','multiple':'two adjacent cyclic indices, output in optionIds order',
                                'judge':'true when (slot+order+k)%2==0; otherwise false',
                                'blank':'marker+:blank1 through marker+:blank<blankCount>','essay':'marker',
                                'unsaved':'single/judge/essay empty string; multiple empty list; blank blankCount empty strings'}}
        write_json(Path(state['stateDir'])/'fixture.json',fixture)
        frozen=frozen_paper(state['database'],created['id'])
        state.update({'phase':'seeded','paperId':created['id'],'manualTaskId':published['manual'],'autoTaskId':published['auto'],
                      'frozenPaperSha256':hashlib.sha256(json.dumps(frozen,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()})
        write_json(state_path,state)
    finally:
        with contextlib.suppress(Exception):auth.logout(raw,csrf)
        db.pool.close()


def submission_rows(state):
    clone_guard(state['database'])
    task_ids=[str(UUID(state[name])) for name in ('manualTaskId','autoTaskId')]
    selected=','.join("'"+value+"'" for value in task_ids)
    return query_json("SELECT jsonb_build_object('attempts',(SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM public.task_students t WHERE task_id IN ("+selected+")),"
                      "'answers',(SELECT coalesce(jsonb_agg(to_jsonb(a) ORDER BY a.id),'[]'::jsonb) FROM public.answer_records a JOIN public.task_students t ON t.id=a.task_student_id WHERE t.task_id IN ("+selected+")));",state['database'])


def audit(args):
    state,state_path=load_state(args.state);clone_guard(state['database'])
    fixture=json.loads((Path(state['stateDir'])/'fixture.json').read_text())
    rows=submission_rows(state);attempts=rows['attempts'] or [];answers=rows['answers'] or []
    issues={}
    def issue(label):issues[label]=issues.get(label,0)+1
    expected_students={student['studentId'] for student in fixture['students']}
    expected_items={item['paperItemId'] for item in fixture['items']}
    by_attempt={}
    for answer in answers:by_attempt.setdefault(answer['task_student_id'],[]).append(answer)
    scenario_reports={}
    for scenario,key in [('manual','manualTaskId'),('auto','autoTaskId')]:
        scoped=[attempt for attempt in attempts if attempt['task_id']==fixture[key]]
        if len(scoped)!=27 or {a['student_id'] for a in scoped}!=expected_students:issue(scenario+'_recipient_set')
        for student in fixture['students']:
            expected_attempt=student[scenario+'TaskStudentId']
            matches=[a for a in scoped if a['student_id']==student['studentId'] and a['id']==expected_attempt]
            if len(matches)!=1:issue(scenario+'_attempt_identity');continue
            attempt=matches[0]
            if attempt['status']!='submitted':issue(scenario+'_not_submitted')
            if attempt['submission_source']!=('student' if scenario=='manual' else 'timeout'):issue(scenario+'_submission_source')
            if scenario=='auto' and attempt['status']=='submitted':
                deadline=datetime.fromisoformat(attempt['effective_deadline_at'])
                submitted=datetime.fromisoformat(attempt['submitted_at'])
                if not deadline<=submitted<=deadline+timedelta(seconds=15):issue('auto_submit_latency')
            actual=by_attempt.get(expected_attempt,[])
            if len(actual)!=30 or {a['paper_item_id'] for a in actual}!=expected_items:issue(scenario+'_answer_set')
            indexed={a['paper_item_id']:a for a in actual}
            for item in fixture['items']:
                answer=indexed.get(item['paperItemId'])
                if answer is None:issue(scenario+'_missing_answer');continue
                saved=scenario=='manual' or item['order']<=5
                revision=3 if scenario=='manual' else 1
                expected=answer_for(fixture['runId'],student['slot'],item,revision) if saved else blank_answer(item)
                if answer['answer_content']!=expected:issue(scenario+'_answer_content')
                version=max(revision if saved else 0,1)+(1 if item['questionType'] in OBJECTIVE else 0)
                if answer['version']!=version:issue(scenario+'_answer_version')
                if answer['grading_draft'] is not None or answer['graded_by'] is not None:issue(scenario+'_unexpected_teacher_grade')
                if answer['comment']!='':issue(scenario+'_unexpected_comment')
                if item['questionType'] in OBJECTIVE:
                    correct=set(expected)==set(item['referenceAnswer']) if item['questionType']=='multiple' else expected==item['referenceAnswer']
                    expected_score=Decimal(str(item['score'])) if correct else Decimal(0)
                    if answer['score'] is None or Decimal(str(answer['score']))!=expected_score:issue(scenario+'_score')
                    if answer['grading_source']!='auto' or answer['graded_at']!=attempt['submitted_at']:issue(scenario+'_auto_grade_metadata')
                elif any(answer[field] is not None for field in ('score','grading_source','graded_at')):
                    issue(scenario+'_subjective_grade')
        scenario_reports[scenario]={'recipients':len(scoped),'submitted':sum(a['status']=='submitted' for a in scoped),
                                    'answers':sum(len(by_attempt.get(a['id'],[])) for a in scoped)}
    if len(answers)!=27*30*2 or len({a['id'] for a in answers})!=len(answers):issue('answer_cardinality')
    frozen=frozen_paper(state['database'],state['paperId'])
    frozen_hash=hashlib.sha256(json.dumps(frozen,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
    if frozen_hash!=state['frozenPaperSha256']:issue('frozen_paper_changed')
    before=json.loads((Path(state['stateDir'])/'production-before.json').read_text())
    after=preservation_baseline()
    for key in before:
        if before[key]!=after[key]:issue('preservation_'+key)
    clone_before=json.loads((Path(state['stateDir'])/'clone-media-before.json').read_text())
    clone_after={'media':tree_hash(Path(state['runtime'])/'media'),
                 'recognitions':tree_hash(Path(state['runtime'])/'recognitions')}
    if clone_before!=clone_after:issue('clone_media_changed')
    report={'ok':not issues,'scenarios':scenario_reports,'issues':issues,'productionPreserved':all(before[k]==after[k] for k in before),
            'frozenPaperPreserved':frozen_hash==state['frozenPaperSha256'],
            'cloneMediaPreserved':clone_before==clone_after,'databaseRetained':True}
    write_json(Path(state['stateDir'])/'audit.json',report)
    return report


def snapshot(args):
    state,_=load_state(args.state)
    rows=submission_rows(state)
    value=hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
    report={'sha256':value,'attempts':len(rows['attempts'] or []),'answers':len(rows['answers'] or [])}
    if args.output:write_json(args.output,report)
    return report


def service_state(name):
    properties=('MainPID','ControlGroup','NRestarts','ActiveState')
    output=run(['systemctl','show',name,*['--property='+key for key in properties]]).decode()
    return dict(line.split('=',1) for line in output.splitlines() if '=' in line)


def cpu_ticks():
    values=[int(value) for value in Path('/proc/stat').read_text().splitlines()[0].split()[1:9]]
    return sum(values),values[3],values[4]


def cgroup_memory(service):
    group=service.get('ControlGroup','')
    if not group:return {'cgroupMemoryBytes':None,'cgroupRssBytesApprox':None}
    root=Path('/sys/fs/cgroup').resolve()
    folder=(root/group.lstrip('/')).resolve()
    require(folder.is_relative_to(root),'Cgroup path boundary rejected')
    current=folder/'memory.current'
    stats=folder/'memory.stat'
    values={line.split()[0]:int(line.split()[1]) for line in stats.read_text().splitlines()} if stats.exists() else {}
    return {'cgroupMemoryBytes':int(current.read_text()) if current.exists() else None,
            'cgroupRssBytesApprox':values.get('anon',values.get('rss',0))+values.get('file_mapped',values.get('mapped_file',0)) if values else None}


def monitor(args):
    state,_=load_state(args.state);clone_guard(state['database'])
    output=Path(state['stateDir'])/'resources.jsonl'
    started=time.monotonic()
    samples=0
    previous_cpu=cpu_ticks()
    guard_reason=None
    temporary_stopped=False
    with output.open('a') as target:
        output.chmod(0o600)
        while time.monotonic()-started<args.seconds:
            memory={line.split(':',1)[0]:line.split(':',1)[1].strip() for line in Path('/proc/meminfo').read_text().splitlines()}
            available=int(memory.get('MemAvailable','0 kB').split()[0])*1024
            temporary=service_state(state['service'])
            production=service_state('qingjuan.service')
            website=service_state('personal-notebook.service')
            pid=int(temporary.get('MainPID','0') or 0)
            rss=None
            if pid and Path(f'/proc/{pid}/status').exists():
                status=Path(f'/proc/{pid}/status').read_text().splitlines()
                rss=next((line.split(':',1)[1].strip() for line in status if line.startswith('VmRSS:')),None)
            current_cpu=cpu_ticks()
            elapsed_ticks=current_cpu[0]-previous_cpu[0]
            cpu_busy=round(100*(elapsed_ticks-(current_cpu[1]-previous_cpu[1])-(current_cpu[2]-previous_cpu[2]))/elapsed_ticks,2) if elapsed_ticks>0 else None
            cpu_iowait=round(100*(current_cpu[2]-previous_cpu[2])/elapsed_ticks,2) if elapsed_ticks>0 else None
            previous_cpu=current_cpu
            reasons=[]
            if available<700*1024*1024:reasons.append('memory_available_below_700MiB')
            if production.get('ActiveState')!='active':reasons.append('production_qingjuan_not_active')
            if website.get('ActiveState')!='active':reasons.append('production_website_not_active')
            if reasons:
                guard_reason=reasons
                guard={'triggered':True,'reasons':reasons,'elapsedSeconds':round(time.monotonic()-started,3),
                       'temporaryStopRequested':True,'productionServicesModified':False}
                write_json(Path(state['stateDir'])/'guard.json',guard)
                with contextlib.suppress(Exception):
                    run(['systemctl','stop',state['service']],timeout=30)
                    temporary_stopped=service_state(state['service']).get('ActiveState')=='inactive'
                guard['temporaryStopped']=temporary_stopped
                write_json(Path(state['stateDir'])/'guard.json',guard)
            counts={} if guard_reason else query_json("SELECT jsonb_build_object('cloneAppConnections',count(*) FILTER(WHERE datname='"+state['database']+"' AND usename='qingjuan_app'),"
                              "'cloneWaitingLocks',count(*) FILTER(WHERE datname='"+state['database']+"' AND wait_event_type='Lock'),"
                              "'productionAppConnections',count(*) FILTER(WHERE datname='qingjuan' AND usename='qingjuan_app')) FROM pg_stat_activity;",'postgres')
            memory_usage={'cgroupMemoryBytes':None,'cgroupRssBytesApprox':None}
            if not guard_reason:
                with contextlib.suppress(OSError):memory_usage=cgroup_memory(temporary)
            row={'elapsedSeconds':round(time.monotonic()-started,3),'loadAverage':list(os.getloadavg()),
                 'cpuBusyPercent':cpu_busy,'cpuIoWaitPercent':cpu_iowait,
                 'memoryAvailableBytes':available,'serviceRss':rss,'servicePidPresent':bool(pid),
                 'temporaryActiveState':temporary.get('ActiveState'),
                 'temporaryNRestarts':int(temporary.get('NRestarts','0') or 0),
                 'productionActiveState':production.get('ActiveState'),'websiteActiveState':website.get('ActiveState'),
                 'guardTriggered':bool(reasons),**memory_usage,**counts}
            target.write(json.dumps(row)+'\n');target.flush();samples+=1
            if guard_reason:break
            time.sleep(min(args.interval,max(0,args.seconds-(time.monotonic()-started))))
    report={'ok':guard_reason is None,'samples':samples,'report':str(output),'httpProbesPerformed':False,
            'guardTriggered':guard_reason is not None,'guardReasons':guard_reason or [],
            'temporaryStopped':temporary_stopped,'productionServicesModified':False}
    write_json(Path(state['stateDir'])/'monitor-summary.json',report)
    return report


def cleanup(args):
    require(args.route_removed,'Remove the temporary Nginx route before cleanup and pass --route-removed')
    state,state_path=load_state(args.state)
    run(['systemctl','stop',state['service']])
    clone_guard(state['database'])
    sql("UPDATE auth.sessions SET revoked_at=greatest(clock_timestamp(),created_at),revoked_reason='restored' WHERE revoked_at IS NULL;",state['database'])
    state['phase']='stopped-sessions-revoked-database-retained'
    write_json(state_path,state)
    return {'ok':True,'temporaryServiceStopped':True,'cloneSessionsRevoked':True,'databaseRetained':True,
            'mediaAndEvidenceRetained':True,'productionChanged':False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    prepare_parser=sub.add_parser('prepare')
    backup=prepare_parser.add_mutually_exclusive_group(required=True)
    backup.add_argument('--backup-receipt',type=Path)
    backup.add_argument('--backup-script',type=Path)
    prepare_parser.add_argument('--run-id')
    prepare_parser.add_argument('--token')
    prepare_parser.add_argument('--public-prefix')
    prepare_parser.add_argument('--port',type=int,default=18082)
    prepare_parser.add_argument('--public-origin',default='https://zhangbenchley.cn')
    prepare_parser.add_argument('--manual-minutes',type=int,default=30)
    for name in ('audit','cleanup','monitor','snapshot-submissions','_seed'):
        action=sub.add_parser(name);action.add_argument('--state',type=Path,required=True)
        if name=='cleanup':action.add_argument('--route-removed',action='store_true')
        if name=='monitor':
            action.add_argument('--seconds',type=float,default=300)
            action.add_argument('--interval',type=float,default=2)
        if name=='snapshot-submissions':action.add_argument('--output',type=Path)
    args=parser.parse_args()
    require(sys.platform.startswith('linux') and os.geteuid()==0,'Cloud operations require Linux root')
    os.umask(0o077)
    if args.command=='prepare':
        require(5<=args.manual_minutes<=120,'Manual time limit must be between 5 and 120 minutes')
        report=prepare(args)
    elif args.command=='_seed':seed(args);return 0
    elif args.command=='audit':report=audit(args)
    elif args.command=='monitor':
        require(0<args.seconds<=3600 and 0.2<=args.interval<=60,'Invalid resource sampling interval')
        report=monitor(args)
    elif args.command=='snapshot-submissions':report=snapshot(args)
    else:report=cleanup(args)
    print(json.dumps(report,ensure_ascii=False))
    return 0 if report.get('ok',True) else 1


if __name__=='__main__':
    try:raise SystemExit(main())
    except LoadError as error:
        print(json.dumps({'ok':False,'reason':str(error),'privateDataPrinted':False},ensure_ascii=False))
        raise SystemExit(1)
    except (Exception,KeyboardInterrupt):
        print(json.dumps({'ok':False,'reason':'Private operation failed; retained evidence for review','privateDataPrinted':False}))
        raise SystemExit(1)
