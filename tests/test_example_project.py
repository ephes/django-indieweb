"""Smoke tests for the development-only ``example_project.py`` harness."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

_SMOKE_SCRIPT = """
import json
import sys

sys.path.insert(0, sys.argv[1])
import example_project  # noqa: F401  (configures settings and URLs)

from django.conf import settings
from django.core.management import call_command
from django.test import Client
from django.test.utils import setup_test_environment

setup_test_environment()
call_command("migrate", verbosity=0)
example_project.set_site_domain()
client = Client()
response = client.get("/")
login = client.get("/accounts/login/", {"next": "/indieweb/tokens/"})
webmention = client.post("/indieweb/webmention/", {"source": "nonsense", "target": "http://localhost:8000/"})
elsewhere = client.post(
    "/indieweb/webmention/", {"source": "https://a.example/", "target": "http://elsewhere.example/"}
)
print(json.dumps({
    "status": response.status_code,
    "x_frame_options": response.get("X-Frame-Options"),
    "templates": [t.name for t in response.templates if t.name],
    "middleware": list(settings.MIDDLEWARE),
    "body": response.content.decode(),
    "login": [login.status_code, "csrfmiddlewaretoken" in login.content.decode()],
    "webmention": webmention.content.decode(),
    "elsewhere": elsewhere.content.decode(),
}))
"""


def _run_example_project(tmp_path):
    env = {key: value for key, value in os.environ.items() if key != "DJANGO_SETTINGS_MODULE"}
    env["DJANGO_SECRET_KEY"] = "example-project-smoke-test-secret"  # noqa: S105
    env["DJANGO_ALLOWED_HOSTS"] = "testserver"
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", _SMOKE_SCRIPT, str(REPO_ROOT)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_example_project_renders_file_template_with_clickjacking_protection(tmp_path):
    payload = _run_example_project(tmp_path)

    assert payload["status"] == 200
    assert "django.middleware.clickjacking.XFrameOptionsMiddleware" in payload["middleware"]
    assert payload["x_frame_options"] == "DENY"
    assert "example_project/test_page.html" in payload["templates"]
    assert "<title>Test Webmention Page</title>" in payload["body"]
    assert 'rel="webmention"' in payload["body"]
    assert "curl -i http://testserver/indieweb/webmention/ \\\n" in payload["body"]
    assert '"target=http://localhost:8000/"' in payload["body"]
    assert payload["login"] == [200, True]
    assert payload["elsewhere"] == "target is not on this site"
    assert payload["webmention"] != payload["elsewhere"]


def test_example_project_has_no_inline_runtime_template():
    source = (REPO_ROOT / "example_project.py").read_text()

    assert "Template(" not in source
    assert (REPO_ROOT / "examples" / "templates" / "example_project" / "test_page.html").is_file()


_QUICK_START_SCRIPT = """
import sys

from django.conf import settings

settings.configure(
    SECRET_KEY="quick-start-test",
    ROOT_URLCONF=__name__,
    ALLOWED_HOSTS=["localhost"],
    MIDDLEWARE=[
        "django.contrib.sessions.middleware.SessionMiddleware",
        "django.contrib.auth.middleware.AuthenticationMiddleware",
        "django.contrib.messages.middleware.MessageMiddleware",
    ],
    TEMPLATES=[{
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": [
            "django.template.context_processors.request",
            "django.contrib.auth.context_processors.auth",
            "django.contrib.messages.context_processors.messages",
        ]},
    }],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    # The apps of a new Django project, followed by those the README names.
    INSTALLED_APPS=[
        "django.contrib.admin",
        "django.contrib.auth",
        "django.contrib.contenttypes",
        "django.contrib.sessions",
        "django.contrib.messages",
        *sys.argv[1].split(","),
    ],
    LOGIN_URL="admin:login",
    SITE_ID=1,
)

import django

django.setup()

from django.contrib import admin
from django.core.management import call_command
from django.urls import include, path

urlpatterns = [path("admin/", admin.site.urls), path("indieweb/", include("indieweb.urls"))]

from django.test import Client

call_command("migrate", verbosity=0)
page = Client(SERVER_NAME="localhost").get("/indieweb/auth/", follow=True)
assert page.status_code == 200, page.status_code
assert b"id_username" in page.content
"""


@pytest.mark.parametrize("page", ["README.rst", "docs/index.rst", "docs/tutorial.rst"])
def test_quick_start_names_every_app_a_new_project_needs(page):
    text = (REPO_ROOT / page).read_text()
    listed = re.search(r"INSTALLED_APPS = \[\n(.*?)\n *\]", text, re.S)
    assert listed is not None
    apps = re.findall(r"'([\w.]+)'", listed[1])
    assert "SITE_ID = 1" in text
    assert "LOGIN_URL = 'admin:login'" in text

    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", _QUICK_START_SCRIPT, ",".join(apps)],
        env={key: value for key, value in os.environ.items() if key != "DJANGO_SETTINGS_MODULE"},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr


_DEBUG_CLIENT_SCRIPT = """
import os
import sys

sys.path.insert(0, sys.argv[1])
import example_project

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test.utils import get_runner
from django.conf import settings

import client


class DebugClientTest(StaticLiveServerTestCase):
    def test_flow(self):
        User.objects.create_user("synthetic", password="synthetic")
        os.environ.update(USERNAME="synthetic", PASSWORD="synthetic", BASE_URL=self.live_server_url + "/")
        client.main([])


sys.exit(bool(get_runner(settings)(verbosity=0).run_tests(["__main__"])))
"""


def test_debug_client_walks_the_example_project(tmp_path):
    env = {key: value for key, value in os.environ.items() if key != "DJANGO_SETTINGS_MODULE"}
    env["DJANGO_SECRET_KEY"] = "example-project-smoke-test-secret"  # noqa: S105
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", _DEBUG_CLIENT_SCRIPT, str(REPO_ROOT)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    steps = result.stdout.splitlines()
    assert "token: 201" in steps
    assert "micropub: 201" in steps
    assert "auth verification: 200" in steps
