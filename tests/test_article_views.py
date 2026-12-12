"""search_articles orders on views, so a lost read changes what people are shown."""

from sqlalchemy import select

from app import knowledge
from app.models import KnowledgeArticle


def first_slug(app) -> str:
    with app.state.session_factory() as session:
        knowledge.install_starter_articles(session)
        return session.scalar(select(KnowledgeArticle.slug))


def views(app, slug: str) -> int:
    with app.state.session_factory() as session:
        return session.scalar(select(KnowledgeArticle.views).where(KnowledgeArticle.slug == slug))


def test_two_people_opening_the_same_page_both_count(app):
    """Read, add one, write back loses one of these every time."""
    slug = first_slug(app)
    start = views(app, slug)
    factory = app.state.session_factory
    with factory() as a, factory() as b:
        knowledge.read_article(a, slug)
        knowledge.read_article(b, slug)
    assert views(app, slug) == start + 2


def test_several_at_once_all_count(app):
    slug = first_slug(app)
    start = views(app, slug)
    factory = app.state.session_factory
    sessions = [factory() for _ in range(5)]
    try:
        for session in sessions:
            knowledge.read_article(session, slug)
    finally:
        for session in sessions:
            session.close()
    assert views(app, slug) == start + 5


def test_one_read_still_counts_one(app):
    slug = first_slug(app)
    start = views(app, slug)
    with app.state.session_factory() as session:
        knowledge.read_article(session, slug)
    assert views(app, slug) == start + 1


def test_the_article_comes_back_with_the_new_count_on_it(app):
    slug = first_slug(app)
    with app.state.session_factory() as session:
        before = knowledge.read_article(session, slug).views
        after = knowledge.read_article(session, slug).views
    assert after == before + 1


def test_a_slug_that_is_not_there_is_still_none(app):
    with app.state.session_factory() as session:
        assert knowledge.read_article(session, "no-such-article") is None
