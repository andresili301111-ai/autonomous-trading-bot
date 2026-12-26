from autotrader.integrations import (
    UPSTREAM_PROJECTS,
    IntegrationRole,
    get_upstream_project,
)


def test_all_three_upstream_projects_are_registered():
    assert {project.name for project in UPSTREAM_PROJECTS} == {
        "NautilusTrader",
        "VeighNa (vn.py)",
        "QuantConnect LEAN",
    }


def test_upstream_roles_are_separated():
    roles = {project.name: project.role for project in UPSTREAM_PROJECTS}
    assert roles["NautilusTrader"] is IntegrationRole.EVENT_DRIVEN_ENGINE
    assert roles["VeighNa (vn.py)"] is IntegrationRole.BROKER_GATEWAY
    assert roles["QuantConnect LEAN"] is IntegrationRole.RESEARCH_BACKTEST_ENGINE


def test_unknown_upstream_project_fails_clearly():
    try:
        get_upstream_project("not-a-project")
    except KeyError as error:
        assert "not-a-project" in str(error)
    else:
        raise AssertionError("Unknown project should raise KeyError")
