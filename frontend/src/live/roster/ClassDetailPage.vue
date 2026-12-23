<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import { resolveReturnTo } from "../navigation/return-to";
import { useClassWorkspace } from "./flows";
import DraftDecision from "./DraftDecision.vue";
import PageHeading from "../../shared/components/PageHeading.vue";
import SubjectSelect from "../SubjectSelect.vue";
const { router, loading, error, notice, classroom, session, can, saving, begin, archive, tab, changeTab, search, searchStudents, students, openStudent, rosterFilters, updateQuery, teachers, editor, editorError, editorErrorCode, reloadEditor, teacherDraft, candidateError, candidateId, candidateOptions, candidateSubject, candidateLoading, searchCandidates, onCandidateEnd, addTeacher, guard, save, student, studentLoading, closeStudent, canManageStudent, canResetStudent, toggleStudent, leaveStudent, title, form, moveModeChanged, targetKeyword, loadTargets, targetError, targets, classId, targetPage, load, detailRefreshNeededId } = useClassWorkspace();
const route = useRoute();
const classBack = computed(() => resolveReturnTo(route.query, { to: "/live/teacher/classes", label: "← 班级" }, route.path));
</script>

<template>
  <section class="roster-workspace" v-loading="loading">
    <router-link :to="classBack.to" class="back-link" data-testid="return-contextual">{{ classBack.label }}</router-link>
    <el-alert v-if="notice" :title="notice" type="success" :closable="true" @close="notice = ''" class="roster-alert" />
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="roster-alert"><el-button link type="primary" @click="load">重试读取</el-button></el-alert>
    <template v-if="classroom">
      <PageHeading class="roster-heading" :title="classroom.name"><p class="muted roster-description">{{ classroom.schoolYear }} · {{ classroom.gradeLevel }}年级 {{ classroom.classNumber }}班 · 建班人：{{ classroom.managedByName }} · {{ can('manageRoster') ? '管理员' : '任课教师' }} · {{ classroom.status === 'active' ? '使用中' : '已归档' }}</p><p class="muted roster-description">在籍 {{ classroom.studentCount }} 人（含停用账号） · 可发布 {{ classroom.eligibleStudentCount }} 人</p><template #actions><el-button v-if="can('edit')" :disabled="saving" @click="begin('rename')">修改班名</el-button><el-tooltip v-if="can('archive')" :disabled="!classroom.studentCount" content="仍有在籍学生，需先处理归属"><span><el-button :disabled="saving || classroom.studentCount > 0" @click="archive">归档班级</el-button></span></el-tooltip></template></PageHeading>
      <el-tabs :model-value="tab" :before-leave="guard.allow" @tab-change="changeTab"><el-tab-pane name="students" label="学生名单" /><el-tab-pane name="teachers" label="任教配置" /></el-tabs>
      <el-card v-if="tab === 'students'" shadow="never">
        <form class="roster-toolbar" @submit.prevent="searchStudents"><el-input v-model="search.keyword" aria-label="学生关键词" placeholder="搜索姓名或学号" :maxlength="100" clearable /><el-select v-model="search.status" aria-label="学生状态筛选"><el-option value="all" label="全部账号状态" /><el-option value="active" label="正常账号" /><el-option value="disabled" label="停用账号" /></el-select><el-button native-type="submit">查询学生</el-button><el-button v-if="can('manageRoster')" type="primary" :disabled="saving" @click="begin('newStudent')">新增学生</el-button></form>
        <el-table :data="students?.items ?? []" empty-text="没有符合条件的在籍学生" row-key="id"><el-table-column prop="name" label="姓名" min-width="160" /><el-table-column prop="identityNumber" label="学号" min-width="180" /><el-table-column label="账号状态" width="130"><template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : 'info'">{{ row.status === 'active' ? '正常' : '已停用' }}</el-tag></template></el-table-column><el-table-column label="操作" width="130"><template #default="{ row }"><el-button link type="primary" @click="openStudent(row.id)">查看学生</el-button></template></el-table-column></el-table>
        <el-pagination class="roster-pagination" :current-page="rosterFilters.page" :page-size="rosterFilters.pageSize" :page-sizes="[...new Set([rosterFilters.pageSize, 20, 50, 100])].sort((a, b) => a - b)" :total="students?.total ?? 0" layout="total, sizes, prev, pager, next" @current-change="(page: number) => updateQuery({ page: String(page) })" @size-change="(size: number) => updateQuery({ pageSize: String(size), page: '1' })" />
        <p class="muted roster-note">名单变化只影响后续发布；已发布任务和历史答卷保留。</p>
      </el-card>
      <el-card v-else shadow="never"><div class="roster-section-heading"><h2>当前任教教师</h2><el-button v-if="can('manageTeachers') && teachers?.canManage && editor !== 'teachers'" type="primary" @click="begin('teachers')">编辑任教配置</el-button></div>
        <el-alert v-if="editor === 'teachers' && editorError" :title="editorError" type="error" :closable="false" class="roster-alert"><el-button v-if="editorErrorCode === 'UPDATE_CONFLICT'" link @click="reloadEditor">重新加载</el-button></el-alert>
        <el-table :data="editor === 'teachers' ? teacherDraft : teachers?.teachers ?? []" empty-text="尚未配置任教教师"><el-table-column prop="name" label="教师" min-width="180" /><el-table-column label="任教学科" min-width="200"><template #default="{ row }"><SubjectSelect v-if="editor === 'teachers'" v-model="row.subject" mode="entry" aria-label="任教学科" :disabled="saving" /><span v-else>{{ row.subject }}</span></template></el-table-column><el-table-column v-if="editor === 'teachers'" label="操作" width="100"><template #default="{ $index }"><el-button link type="danger" :disabled="saving" @click="teacherDraft.splice($index, 1)">移除任教</el-button></template></el-table-column></el-table>
        <div v-if="editor === 'teachers'" class="teacher-editor">
          <el-alert v-if="candidateError" :title="candidateError" type="error" :closable="false" />
          <div class="roster-toolbar"><el-select v-model="candidateId" class="teacher-candidate-select" aria-label="选择任教教师" placeholder="选择教师" filterable remote :debounce="0" :remote-method="searchCandidates" :loading="candidateLoading" no-data-text="没有找到" no-match-text="没有找到" :disabled="saving" @end-reached="onCandidateEnd"><el-option v-for="person in candidateOptions" :key="person.id" :value="person.id" :label="person.label" :disabled="person.disabled" /></el-select><SubjectSelect v-model="candidateSubject" mode="entry" aria-label="新增任教学科" :disabled="saving" /><el-button :disabled="saving" @click="addTeacher">添加任教</el-button></div>
          <div class="roster-footer"><el-button :disabled="saving" @click="guard.allow">取消编辑</el-button><el-button type="primary" :loading="saving" @click="save">保存任教配置</el-button></div>
        </div>
      </el-card>
    </template>
  </section>

  <el-drawer :model-value="!!student || studentLoading" title="学生资料" size="460px" :before-close="async (done: () => void) => { if (await guard.allow()) { await closeStudent(); done(); } }">
    <div v-loading="studentLoading"><template v-if="student"><el-descriptions :column="1" border><el-descriptions-item label="姓名">{{ student.name }}</el-descriptions-item><el-descriptions-item label="学号">{{ student.identityNumber }}</el-descriptions-item><el-descriptions-item label="账号状态">{{ student.status === 'active' ? '正常' : '已停用' }}</el-descriptions-item><el-descriptions-item v-if="student.canManage || student.canResetPassword" label="登录名">{{ student.loginName }}</el-descriptions-item><el-descriptions-item label="当前班级">{{ classroom?.name }}</el-descriptions-item></el-descriptions>
      <el-alert v-if="detailRefreshNeededId" title="操作已成功，正在重新读取学生资料；读取失败时请重试，不必重复提交。" type="info" :closable="false" class="roster-alert"><el-button :disabled="saving" link type="primary" @click="load">重试读取学生资料</el-button></el-alert>
      <div v-else-if="canManageStudent" class="student-actions"><el-button @click="begin('editStudent')" :disabled="saving">编辑资料</el-button><el-button @click="toggleStudent" :disabled="saving">{{ student.status === 'active' ? '停用账号' : '启用账号' }}</el-button><el-button @click="begin('password')" :disabled="saving">重置密码</el-button><el-button @click="begin('move')" :disabled="saving">调整班级</el-button><el-button type="danger" plain @click="leaveStudent" :disabled="saving">办理离班</el-button></div><div v-else-if="canResetStudent" class="student-actions"><el-button @click="begin('password')" :disabled="saving">重置密码</el-button></div><p v-else class="muted roster-note">你可以查看基本资料。班级和名单由管理员维护。</p>
    </template></div>
  </el-drawer>
  <el-dialog :model-value="!!editor && editor !== 'teachers'" :title="title" class="roster-editor-dialog" top="5vh" width="560px" :close-on-click-modal="false" :show-close="!saving" :before-close="async (done: () => void) => { if (await guard.allow()) done(); }">
    <el-alert v-if="editorError" :title="editorError" type="error" :closable="false" class="roster-alert"><el-button v-if="editorErrorCode === 'UPDATE_CONFLICT'" link type="primary" @click="reloadEditor">重新加载</el-button></el-alert>
    <el-form label-position="top" @submit.prevent="save">
      <el-form-item v-if="['rename', 'newStudent', 'editStudent'].includes(editor ?? '')" :label="editor === 'rename' ? '班级名称' : '姓名'"><el-input v-model="form.name" :aria-label="editor === 'rename' ? '修改班级名称' : '学生姓名'" :disabled="saving" /></el-form-item>
      <template v-if="editor === 'newStudent' || editor === 'editStudent'"><el-form-item label="登录名"><el-input v-model="form.loginName" aria-label="学生登录名" autocomplete="off" :disabled="saving" /></el-form-item><el-form-item label="学号"><el-input v-model="form.identityNumber" aria-label="学生学号" :disabled="saving" /></el-form-item><el-form-item v-if="editor === 'editStudent'" label="账号状态"><el-select v-model="form.status" aria-label="编辑账号状态" :disabled="saving"><el-option value="active" label="正常" /><el-option value="disabled" label="停用" /></el-select></el-form-item></template>
      <template v-if="editor === 'newStudent' || editor === 'password'"><el-form-item :label="editor === 'newStudent' ? '初始密码' : '新密码'"><el-input v-model="form.password" :aria-label="editor === 'newStudent' ? '学生初始密码' : '学生新密码'" type="password" autocomplete="new-password" show-password :disabled="saving" /></el-form-item><el-form-item label="确认密码"><el-input v-model="form.confirmation" aria-label="确认学生密码" type="password" autocomplete="new-password" :disabled="saving" /></el-form-item><p class="muted">请输入15–128个字符，空格按原文保留。请妥善告知学生，系统不会回显密码。</p></template>
      <template v-if="editor === 'move'"><el-form-item label="调整方式"><el-radio-group v-model="form.mode" @change="moveModeChanged" :disabled="saving"><el-radio value="transfer">同学年转班</el-radio><el-radio value="join">跨学年续班</el-radio></el-radio-group></el-form-item><el-form-item label="目标学年"><el-input v-model="form.targetYear" aria-label="目标学年" :disabled="saving || form.mode === 'transfer'" /></el-form-item><div class="roster-toolbar"><el-input v-model="targetKeyword" aria-label="目标班级关键词" placeholder="班级关键词" :disabled="saving" /><el-button :disabled="saving" @click="loadTargets()">查询目标班级</el-button></div><el-alert v-if="targetError" :title="targetError" type="warning" :closable="false" /><el-form-item label="目标班级"><el-select v-model="form.targetClassId" aria-label="目标班级" placeholder="选择自己负责的班级" :disabled="saving"><el-option v-for="target in targets?.items ?? []" :key="target.id" :value="target.id" :label="`${target.schoolYear} · ${target.name}`" :disabled="target.id === classId" /></el-select></el-form-item><el-pagination :current-page="targetPage" :page-size="20" :total="targets?.total ?? 0" layout="total, prev, pager, next" @current-change="loadTargets" /><p class="muted">仅可调整到自己负责的使用中班级，历史任务名单不会改变。</p></template>
    </el-form>
    <template #footer><el-button :disabled="saving" @click="guard.allow">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></template>
  </el-dialog>
  <DraftDecision :model-value="guard.visible.value" @choose="guard.settle" />
</template>

<style scoped>
.roster-workspace { min-width: 0; }
.back-link { display: inline-block; color: #0f766e; margin-bottom: 20px; }
.roster-heading { flex-wrap: wrap; }
.roster-heading :deep(.heading-actions) { padding-top: 4px; }
.roster-heading > :deep(div:first-child) { min-width: 0; flex: 1; }
.roster-description { margin-bottom: 8px; font-size: 12px; line-height: 1.7; overflow-wrap: anywhere; }
.roster-section-heading { display: flex; justify-content: space-between; align-items: flex-start; gap: 20px; flex-wrap: wrap; }
.roster-toolbar { display: flex; align-items: center; gap: 12px; }
.roster-toolbar { margin: 0 0 20px; flex-wrap: wrap; }
.roster-toolbar .el-input, .roster-toolbar .el-select { width: 230px; }
.roster-alert { margin: 16px 0; }
.roster-pagination { justify-content: flex-end; margin-top: 20px; max-width: 100%; overflow-x: auto; padding-bottom: 4px; }
.roster-note { font-size: 12px; margin: 24px 0 0; line-height: 1.8; }
.student-actions { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 24px; }
.student-actions .el-button { margin: 0; }
.teacher-editor { margin-top: 24px; }
.roster-footer { display: flex; justify-content: flex-end; margin-top: 24px; gap: 12px; }
</style>

<style>
.roster-editor-dialog { max-height: 90vh; display: flex; flex-direction: column; }
.roster-editor-dialog .el-dialog__body { overflow-y: auto; }
.roster-editor-dialog .el-dialog__header, .roster-editor-dialog .el-dialog__footer { flex-shrink: 0; }
</style>
