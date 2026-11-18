"""Analysis acceptance reuses real submitted answers in a disposable database."""

from .grading_browser_support import seed_grading_browser_fixture


def seed_analytics_browser_fixture(database, records, media_directory):
    database.require_disposable()
    return seed_grading_browser_fixture(database, records, media_directory)
