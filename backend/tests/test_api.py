"""API and execution engine tests for Ray Compiler."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from app import database  # noqa: E402
from app.config import Settings  # noqa: E402
from app.main import app  # noqa: E402
from app.runner import ExecutionResult, execute_code  # noqa: E402


class RayCompilerTests(unittest.TestCase):
    """End-to-end tests for health, execution, Colab proxy, and project CRUD."""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.test_db = Path(self.tmp_dir.name) / "test_projects.db"
        self.orig_db_path = database.settings.database_path
        database.settings = Settings(
            execution_mode="local",
            colab_bridge_url="",
            colab_bridge_secret="",
            execution_timeout_seconds=10,
            max_output_chars=65536,
            database_path=self.test_db,
        )
        # Patch module settings before calling init_db so local .env.local Neon/B2 creds are never touched in tests
        from app import db_sync as _db_sync

        self.db_patchers = [
            patch("app.main.settings", database.settings),
            patch("app.db_sync.settings", database.settings),
            patch("app.main.init_db", lambda: database.init_db(self.test_db)),
            patch(
                "app.main.list_projects",
                lambda language=None, query=None, owner_id=None: database.list_projects(
                    language, query, owner_id, self.test_db
                ),
            ),
            patch("app.main.get_project", lambda pid: database.get_project(pid, self.test_db)),
            patch(
                "app.main.can_view_project",
                lambda proj, vid: database.can_view_project(proj, vid, self.test_db),
            ),
            patch(
                "app.main.can_edit_project",
                lambda proj, eid: database.can_edit_project(proj, eid, self.test_db),
            ),
            patch(
                "app.main.create_project",
                lambda **kw: database.create_project(db_path=self.test_db, **kw),
            ),
            patch(
                "app.main.update_project",
                lambda pid, **kw: database.update_project(pid, db_path=self.test_db, **kw),
            ),
            patch("app.main.delete_project", lambda pid: database.delete_project(pid, self.test_db)),
            patch("app.main.get_active_profile", lambda: database.get_active_profile(self.test_db)),
            patch(
                "app.main.create_profile",
                lambda **kw: database.create_profile(db_path=self.test_db, **kw),
            ),
            patch(
                "app.main.login_profile",
                lambda u, p: database.login_profile(u, p, self.test_db),
            ),
            patch(
                "app.main.reset_passkey_with_recovery",
                lambda u, rc, np: database.reset_passkey_with_recovery(u, rc, np, self.test_db),
            ),
            patch(
                "app.main.reset_password_by_email",
                lambda em: database.reset_password_by_email(em, self.test_db),
            ),
            patch(
                "app.main.update_profile",
                lambda pid, **kw: database.update_profile(pid, db_path=self.test_db, **kw),
            ),
            patch(
                "app.main.verify_profile_password",
                lambda pid, old_pw: database.verify_profile_password(
                    pid, old_pw, self.test_db
                ),
            ),
            patch(
                "app.main.change_profile_password",
                lambda pid, old_pw, new_pw: database.change_profile_password(
                    pid, old_pw, new_pw, self.test_db
                ),
            ),
            patch(
                "app.main.set_active_profile",
                lambda pid: database.set_active_profile(pid, self.test_db),
            ),
            patch("app.main.delete_profile", lambda pid: database.delete_profile(pid, self.test_db)),
            patch(
                "app.main.search_users_by_username",
                lambda q, cid: database.search_users_by_username(q, cid, self.test_db),
            ),
            patch(
                "app.main.list_friend_state",
                lambda uid: database.list_friend_state(uid, self.test_db),
            ),
            patch(
                "app.main.send_friend_request",
                lambda rid, tu: database.send_friend_request(rid, tu, self.test_db),
            ),
            patch(
                "app.main.respond_friend_request",
                lambda uid, rid, accept: database.respond_friend_request(uid, rid, accept, self.test_db),
            ),
            patch(
                "app.main.cancel_friend_request",
                lambda uid, rid: database.cancel_friend_request(uid, rid, self.test_db),
            ),
            patch(
                "app.main.unfriend",
                lambda uid, fid: database.unfriend(uid, fid, self.test_db),
            ),
            patch(
                "app.main.get_friend_profile_and_projects",
                lambda vid, fid: database.get_friend_profile_and_projects(vid, fid, self.test_db),
            ),
            patch(
                "app.main.list_chat_rooms",
                lambda uid: database.list_chat_rooms(uid, self.test_db),
            ),
            patch(
                "app.main.get_or_create_direct_chat",
                lambda uid, fid: database.get_or_create_direct_chat(uid, fid, self.test_db),
            ),
            patch(
                "app.main.create_group_chat",
                lambda cid, name, mids: database.create_group_chat(cid, name, mids, self.test_db),
            ),
            patch(
                "app.main.add_group_members",
                lambda aid, rid, **kw: database.add_group_members(aid, rid, db_path=self.test_db, **kw),
            ),
            patch(
                "app.main.remove_group_member",
                lambda aid, rid, mid: database.remove_group_member(aid, rid, mid, self.test_db),
            ),
            patch(
                "app.main.get_chat_messages",
                lambda uid, rid: database.get_chat_messages(uid, rid, self.test_db),
            ),
            patch(
                "app.main.send_chat_message",
                lambda uid, rid, content="", **kw: database.send_chat_message(
                    uid, rid, content, db_path=self.test_db, **kw
                ),
            ),
            patch(
                "app.main.edit_chat_message",
                lambda uid, rid, mid, content: database.edit_chat_message(
                    uid, rid, mid, content, self.test_db
                ),
            ),
            patch(
                "app.main.unsend_chat_message",
                lambda uid, rid, mid: database.unsend_chat_message(
                    uid, rid, mid, self.test_db
                ),
            ),
            patch(
                "app.main.forward_chat_message",
                lambda uid, mid, **kw: database.forward_chat_message(
                    uid, mid, db_path=self.test_db, **kw
                ),
            ),
            patch(
                "app.main.clear_chat_messages",
                lambda uid, rid: database.clear_chat_messages(uid, rid, self.test_db),
            ),
            patch(
                "app.main.delete_chat_room",
                lambda uid, rid: database.delete_chat_room(uid, rid, self.test_db),
            ),
            patch(
                "app.main.leave_group_chat",
                lambda uid, rid: database.leave_group_chat(uid, rid, self.test_db),
            ),
            patch(
                "app.main.toggle_pin_chat_room",
                lambda uid, rid, pinned=None: database.toggle_pin_chat_room(uid, rid, pinned, self.test_db),
            ),
            patch(
                "app.main.toggle_pin_chat_message",
                lambda uid, rid, mid, pinned=None: database.toggle_pin_chat_message(uid, rid, mid, pinned, self.test_db),
            ),
            patch(
                "app.main.create_session",
                lambda pid, ttl=30: database.create_session(pid, ttl, self.test_db),
            ),
            patch(
                "app.main.get_profile_by_session",
                lambda tok: database.get_profile_by_session(tok, self.test_db),
            ),
            patch(
                "app.main.delete_session",
                lambda tok: database.delete_session(tok, self.test_db),
            ),
            patch(
                "app.main.get_user_notifications_summary",
                lambda uid: database.get_user_notifications_summary(uid, self.test_db),
            ),
            patch(
                "app.main.get_user_workspace_state",
                lambda uid: database.get_user_workspace_state(uid, self.test_db),
            ),
            patch(
                "app.main.upsert_user_workspace_state",
                lambda uid, **kw: database.upsert_user_workspace_state(
                    uid, db_path=self.test_db, **kw
                ),
            ),
            patch(
                "app.main.verify_admin_password",
                lambda pw: database.verify_admin_password(pw, self.test_db),
            ),
            patch(
                "app.main.change_admin_password",
                lambda cur_pw, new_pw: database.change_admin_password(
                    cur_pw, new_pw, self.test_db
                ),
            ),
            patch(
                "app.main.create_admin_session",
                lambda ttl=12: database.create_admin_session(ttl, self.test_db),
            ),
            patch(
                "app.main.is_valid_admin_session",
                lambda tok: database.is_valid_admin_session(tok, self.test_db),
            ),
            patch(
                "app.main.delete_admin_session",
                lambda tok: database.delete_admin_session(tok, self.test_db),
            ),
            patch(
                "app.main.admin_list_users_overview",
                lambda: database.admin_list_users_overview(self.test_db),
            ),
            patch(
                "app.main.admin_get_user_full_data",
                lambda uid: database.admin_get_user_full_data(uid, self.test_db),
            ),
            patch(
                "app.main.admin_get_chat_messages",
                lambda rid: database.admin_get_chat_messages(rid, self.test_db),
            ),
            patch(
                "app.main.get_profile",
                lambda pid: database.get_profile(pid, self.test_db),
            ),
        ]
        for p in self.db_patchers:
            p.start()
        _db_sync._restored_paths.discard(self.test_db.resolve())
        database.init_db(self.test_db)
        self.client = TestClient(app)

    def tearDown(self) -> None:
        for p in self.db_patchers:
            p.stop()
        database.settings = Settings(
            execution_mode="hybrid",
            colab_bridge_url="",
            colab_bridge_secret="",
            execution_timeout_seconds=15,
            max_output_chars=65536,
            database_path=self.orig_db_path,
        )
        self.tmp_dir.cleanup()

    def test_health_hides_colab_details(self) -> None:
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["engine_ready"])
        self.assertNotIn("colab", str(body).lower())

    def test_languages_endpoint(self) -> None:
        res = self.client.get("/api/languages")
        self.assertEqual(res.status_code, 200)
        langs = {item["id"]: item for item in res.json()["languages"]}
        for expected in ["python", "c", "cpp", "javascript", "typescript", "bash", "html"]:
            self.assertIn(expected, langs)
            self.assertTrue(langs[expected]["available"])
        self.assertIn("java", langs)

    def test_execute_python_with_stdin(self) -> None:
        res = self.client.post(
            "/api/execute",
            json={
                "language": "python",
                "code": "name = input().strip()\nprint(f'Hi {name}')",
                "stdin": "Ray",
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "success")
        self.assertEqual(body["stdout"].strip(), "Hi Ray")
        self.assertEqual(body["exit_code"], 0)

    def test_execute_cpp_compile_and_run(self) -> None:
        res = self.client.post(
            "/api/execute",
            json={
                "language": "cpp",
                "code": '#include <bits/stdc++.h>\nint main(){ std::vector<int> v={20,22}; std::cout << v[0]+v[1] << "\\n"; return 0; }',
                "stdin": "",
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "success")
        self.assertEqual(body["stdout"].strip(), "42")

    def test_packages_catalog_and_missing_library_detection(self) -> None:
        catalog = self.client.get("/api/packages?language=python")
        self.assertEqual(catalog.status_code, 200)
        pkg_names = {p["package"] for p in catalog.json()["packages"]}
        self.assertIn("numpy", pkg_names)
        self.assertIn("pandas", pkg_names)

        missing_run = self.client.post(
            "/api/execute",
            json={
                "language": "python",
                "code": "import definitely_not_installed_lib_xyz\nprint(1)",
                "stdin": "",
            },
        )
        self.assertEqual(missing_run.status_code, 200)
        missing_body = missing_run.json()
        self.assertEqual(missing_body["status"], "runtime_error")
        self.assertEqual(missing_body["missing_library"], "definitely_not_installed_lib_xyz")
        self.assertEqual(missing_body["missing_package"], "definitely_not_installed_lib_xyz")

        with patch("app.main.install_package", new=AsyncMock(return_value=(True, "Loaded 'numpy' successfully."))):
            installed = self.client.post(
                "/api/packages/install",
                json={"language": "python", "package": "numpy"},
            )
            self.assertEqual(installed.status_code, 200)
            self.assertTrue(installed.json()["installed"])

        # Command normalization, Python 3.13 removed-stdlib mapping, & built-in stdlib check
        from app.packages import _parse_requested_packages, detect_missing_library

        self.assertEqual(_parse_requested_packages("pip install numpy, pandas"), ["numpy", "pandas"])
        self.assertEqual(_parse_requested_packages("import speech_recognition"), ["speech_recognition"])
        self.assertEqual(
            detect_missing_library("python", "ModuleNotFoundError: No module named 'audioop'", ""),
            ("audioop", "audioop-lts"),
        )
        builtin_tk = self.client.post(
            "/api/packages/install",
            json={"language": "python", "package": "tkinter"},
        )
        self.assertEqual(builtin_tk.status_code, 200, builtin_tk.text)
        self.assertIn("built into Python", builtin_tk.json()["message"])

    def test_execute_c_compile_error(self) -> None:
        res = self.client.post(
            "/api/execute",
            json={
                "language": "c",
                "code": "int main(void) { return broken_symbol; }",
                "stdin": "",
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "compile_error")
        self.assertNotEqual(body["compile_output"], "")

    def test_execute_javascript_bash_and_typescript(self) -> None:
        js_res = self.client.post(
            "/api/execute",
            json={"language": "javascript", "code": "console.log('JSOK');", "stdin": ""},
        )
        self.assertEqual(js_res.status_code, 200)
        self.assertEqual(js_res.json()["stdout"].strip(), "JSOK")

        bash_res = self.client.post(
            "/api/execute",
            json={"language": "bash", "code": "echo BashOK", "stdin": ""},
        )
        self.assertEqual(bash_res.status_code, 200)
        self.assertEqual(bash_res.json()["stdout"].strip(), "BashOK")

        ts_res = self.client.post(
            "/api/execute",
            json={
                "language": "typescript",
                "code": "const msg: string = 'TSOK'; console.log(msg);",
                "stdin": "",
            },
        )
        self.assertEqual(ts_res.status_code, 200)
        self.assertEqual(ts_res.json()["stdout"].strip(), "TSOK")

    def test_execute_java_respects_runtime_availability(self) -> None:
        from app.languages import LANGUAGES, is_locally_available

        java_res = self.client.post(
            "/api/execute",
            json={
                "language": "java",
                "code": 'public class HelloRay { public static void main(String[] args) { System.out.println("JavaOK"); } }',
                "stdin": "",
            },
        )
        self.assertEqual(java_res.status_code, 200)
        if is_locally_available(LANGUAGES["java"]):
            self.assertEqual(java_res.json()["stdout"].strip(), "JavaOK")
        else:
            self.assertEqual(java_res.json()["status"], "unavailable")

    def test_project_crud_lifecycle(self) -> None:
        created = self.client.post(
            "/api/projects",
            json={
                "title": "Fibonacci Solver",
                "language": "python",
                "code": "print(13)",
                "stdin": "",
                "last_output": "13\n",
                "last_status": "success",
            },
        )
        self.assertEqual(created.status_code, 201)
        project = created.json()["project"]
        pid = project["id"]
        self.assertEqual(project["title"], "Fibonacci Solver")

        listed = self.client.get("/api/projects?q=Fibonacci")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["projects"]), 1)

        updated = self.client.put(
            f"/api/projects/{pid}",
            json={"title": "Fibonacci Fast", "code": "print(21)"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["project"]["title"], "Fibonacci Fast")

        deleted = self.client.delete(f"/api/projects/{pid}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get(f"/api/projects/{pid}").status_code, 404)

    def test_starts_with_zero_projects(self) -> None:
        all_projects = self.client.get("/api/projects")
        self.assertEqual(all_projects.status_code, 200)
        self.assertEqual(all_projects.json()["projects"], [])

    def test_frontend_spa_root_served(self) -> None:
        dist_index = BACKEND_DIR.parent / "frontend" / "dist" / "index.html"
        if dist_index.exists():
            res = self.client.get("/")
            self.assertEqual(res.status_code, 200)
            self.assertIn("Ray Compiler", res.text)

    def test_profile_passkey_recovery_and_unique_username(self) -> None:
        initial = self.client.get("/api/profile")
        self.assertEqual(initial.status_code, 200)
        self.assertIsNone(initial.json()["active_profile"])

        created = self.client.post(
            "/api/profile",
            json={
                "name": "Chayan Ray",
                "username": "@chayan",
                "passkey": "secret123",
                "email": "chayan@example.com",
                "bio": "Building Ray Compiler",
                "preferred_language": "cpp",
                "avatar_color": "#a855f7",
            },
        )
        self.assertEqual(created.status_code, 201)
        body = created.json()
        profile = body["active_profile"]
        recovery_code = body["recovery_code"]
        self.assertEqual(profile["name"], "Chayan Ray")
        self.assertEqual(profile["username"], "chayan")
        self.assertTrue(recovery_code.startswith("RAY-"))
        self.assertNotIn("passkey_hash", profile)
        pid = profile["id"]

        # Unique username check (case-insensitive)
        dup = self.client.post(
            "/api/profile",
            json={"name": "Clone", "username": "CHAYAN", "passkey": "abcd"},
        )
        self.assertEqual(dup.status_code, 409)

        # Logout and test login (wrong passkey -> 401, right passkey -> 200)
        self.assertEqual(self.client.post("/api/profile/logout").status_code, 200)
        self.assertIsNone(self.client.get("/api/profile").json()["active_profile"])

        bad_login = self.client.post(
            "/api/profile/login",
            json={"username": "chayan", "passkey": "wrong"},
        )
        self.assertEqual(bad_login.status_code, 401)

        good_login = self.client.post(
            "/api/profile/login",
            json={"username": "chayan", "passkey": "secret123"},
        )
        self.assertEqual(good_login.status_code, 200)
        self.assertEqual(good_login.json()["active_profile"]["id"], pid)

        # Forgot passkey recovery
        self.client.post("/api/profile/logout")
        recovered = self.client.post(
            "/api/profile/recover",
            json={
                "username": "chayan",
                "recovery_code": recovery_code,
                "new_passkey": "newpass99",
            },
        )
        self.assertEqual(recovered.status_code, 200)
        self.assertEqual(recovered.json()["active_profile"]["id"], pid)

        # Verify new passkey works
        self.client.post("/api/profile/logout")
        relogin = self.client.post(
            "/api/profile/login",
            json={"username": "chayan", "passkey": "newpass99"},
        )
        self.assertEqual(relogin.status_code, 200)

        # Step 1 verify-password rejects wrong old password and accepts valid old password
        verify_wrong = self.client.post(
            "/api/profile/verify-password",
            json={"old_password": "wrongold"},
        )
        self.assertEqual(verify_wrong.status_code, 400)
        verify_ok = self.client.post(
            "/api/profile/verify-password",
            json={"old_password": "newpass99"},
        )
        self.assertEqual(verify_ok.status_code, 200)
        self.assertTrue(verify_ok.json()["verified"])

        # Step 2 change password requires correct old password first
        wrong_old = self.client.post(
            "/api/profile/change-password",
            json={"old_password": "wrongold", "new_password": "changed99"},
        )
        self.assertEqual(wrong_old.status_code, 400)
        bypass_put = self.client.put(
            f"/api/profile/{pid}",
            json={"new_passkey": "bypass99"},
        )
        self.assertEqual(bypass_put.status_code, 400)

        good_change = self.client.post(
            "/api/profile/change-password",
            json={"old_password": "newpass99", "new_password": "changed99"},
        )
        self.assertEqual(good_change.status_code, 200, good_change.text)
        self.assertTrue(good_change.json()["changed"])

        self.client.post("/api/profile/logout")
        old_login_fail = self.client.post(
            "/api/profile/login",
            json={"username": "chayan", "passkey": "newpass99"},
        )
        self.assertEqual(old_login_fail.status_code, 401)
        new_login_ok = self.client.post(
            "/api/profile/login",
            json={"username": "chayan", "passkey": "changed99"},
        )
        self.assertEqual(new_login_ok.status_code, 200)

        removed = self.client.delete(f"/api/profile/{pid}")
        self.assertEqual(removed.status_code, 200)
        self.assertIsNone(removed.json()["active_profile"])

    def test_friends_requests_and_project_visibility_permissions(self) -> None:
        # User A creates profile & 3 projects (private, public view-only, public view+edit)
        ua = self.client.post(
            "/api/profile",
            json={"name": "Alice", "username": "alice", "passkey": "passA"},
        ).json()["active_profile"]
        priv = self.client.post(
            "/api/projects",
            json={"title": "Secret", "language": "python", "code": "print(1)", "visibility": "private"},
        ).json()["project"]
        pub_view = self.client.post(
            "/api/projects",
            json={
                "title": "Demo View",
                "language": "python",
                "code": "print(2)",
                "visibility": "public",
                "public_access": "view",
            },
        ).json()["project"]
        pub_edit = self.client.post(
            "/api/projects",
            json={
                "title": "Collab Edit",
                "language": "python",
                "code": "print(3)",
                "visibility": "public",
                "public_access": "edit",
            },
        ).json()["project"]

        # User B signs up, searches Alice, sends request, cancels it, sends again
        self.client.post("/api/profile/logout")
        ub = self.client.post(
            "/api/profile",
            json={"name": "Bob", "username": "bob", "passkey": "passB"},
        ).json()["active_profile"]
        found = self.client.get("/api/users/search?q=ali").json()["users"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["username"], "alice")

        sent = self.client.post("/api/friends/request", json={"username": "alice"}).json()
        self.assertEqual(len(sent["requested"]), 1)
        req_id = sent["requested"][0]["request_id"]

        canceled = self.client.delete(f"/api/friends/requests/{req_id}").json()
        self.assertEqual(len(canceled["requested"]), 0)

        self.client.post("/api/friends/request", json={"username": "alice"})

        # Alice logs in, sees incoming request, accepts it
        self.client.post("/api/profile/login", json={"username": "alice", "passkey": "passA"})
        alice_friends = self.client.get("/api/friends").json()
        self.assertEqual(len(alice_friends["requests"]), 1)
        inc_id = alice_friends["requests"][0]["request_id"]
        accepted = self.client.post(f"/api/friends/requests/{inc_id}/accept").json()
        self.assertEqual(len(accepted["friends"]), 1)

        # Bob logs in, inspects Alice's profile & public projects
        self.client.post("/api/profile/login", json={"username": "bob", "passkey": "passB"})
        detail = self.client.get(f"/api/friends/{ua['id']}")
        self.assertEqual(detail.status_code, 200)
        proj_map = {p["id"]: p for p in detail.json()["projects"]}
        self.assertNotIn(priv["id"], proj_map)
        self.assertEqual(proj_map[pub_view["id"]]["access_mode"], "view")
        self.assertEqual(proj_map[pub_edit["id"]]["access_mode"], "edit")

        # Bob cannot edit Only-View project, cannot delete any of Alice's projects, CAN edit View+Edit project
        self.assertEqual(
            self.client.put(f"/api/projects/{pub_view['id']}", json={"code": "hack"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(f"/api/projects/{pub_edit['id']}").status_code,
            403,
        )
        edit_ok = self.client.put(
            f"/api/projects/{pub_edit['id']}",
            json={"code": "print(300)"},
        )
        self.assertEqual(edit_ok.status_code, 200)
        self.assertEqual(edit_ok.json()["project"]["code"], "print(300)")

        # Unfriend removes access
        self.assertEqual(self.client.delete(f"/api/friends/{ua['id']}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/friends/{ua['id']}").status_code, 404)
        self.assertIsNotNone(ub)

    def test_direct_chat_and_group_chat(self) -> None:
        ua = self.client.post(
            "/api/profile",
            json={"name": "Alice", "username": "alice_c", "passkey": "pass1"},
        ).json()["active_profile"]
        self.client.post("/api/profile/logout")
        ub = self.client.post(
            "/api/profile",
            json={"name": "Bob", "username": "bob_c", "passkey": "pass2"},
        ).json()["active_profile"]
        self.client.post("/api/friends/request", json={"username": "alice_c"})
        self.client.post("/api/profile/logout")
        uc = self.client.post(
            "/api/profile",
            json={"name": "Carol", "username": "carol_c", "passkey": "pass3"},
        ).json()["active_profile"]
        self.client.post("/api/friends/request", json={"username": "alice_c"})

        # Alice accepts both Bob and Carol
        self.client.post("/api/profile/login", json={"username": "alice_c", "passkey": "pass1"})
        for req in self.client.get("/api/friends").json()["requests"]:
            self.client.post(f"/api/friends/requests/{req['request_id']}/accept")

        # Alice starts 1-on-1 chat with Bob and sends a message
        dm = self.client.post("/api/chats/direct", json={"friend_id": ub["id"]})
        self.assertEqual(dm.status_code, 200)
        dm_id = dm.json()["room"]["id"]
        sent_dm = self.client.post(
            f"/api/chats/{dm_id}/messages",
            json={"content": "Hey Bob!"},
        )
        self.assertEqual(sent_dm.status_code, 201)
        self.assertEqual(sent_dm.json()["message"]["status"], "sent")
        alice_dm_before = self.client.get(f"/api/chats/{dm_id}/messages").json()
        self.assertEqual(alice_dm_before["messages"][0]["status"], "sent")

        # Bob opens DM -> message becomes 'seen' for Alice
        self.client.post("/api/profile/login", json={"username": "bob_c", "passkey": "pass2"})
        bob_dm = self.client.get(f"/api/chats/{dm_id}/messages")
        self.assertEqual(bob_dm.status_code, 200)
        self.client.post("/api/profile/login", json={"username": "alice_c", "passkey": "pass1"})
        alice_dm_after = self.client.get(f"/api/chats/{dm_id}/messages").json()
        self.assertEqual(alice_dm_after["messages"][0]["status"], "seen")
        self.assertIn("Bob", alice_dm_after["messages"][0]["seen_by"])

        # Alice creates a Group Chat with Bob and Carol
        grp = self.client.post(
            "/api/chats/group",
            json={"name": "Ray Coders", "member_ids": [ub["id"], uc["id"]]},
        )
        self.assertEqual(grp.status_code, 201)
        grp_id = grp.json()["room"]["id"]
        self.assertTrue(grp.json()["room"]["is_group"])
        self.assertEqual(len(grp.json()["room"]["members"]), 3)

        grp_sent = self.client.post(f"/api/chats/{grp_id}/messages", json={"content": "Welcome team!"}).json()
        self.assertEqual(grp_sent["message"]["status"], "sent")

        # Carol reads group chat and replies, but cannot read Alice-Bob DM
        self.client.post("/api/profile/login", json={"username": "carol_c", "passkey": "pass3"})
        self.assertEqual(self.client.get(f"/api/chats/{dm_id}/messages").status_code, 404)
        carol_grp = self.client.get(f"/api/chats/{grp_id}/messages")
        self.assertEqual(carol_grp.status_code, 200)
        self.assertEqual(carol_grp.json()["messages"][0]["content"], "Welcome team!")
        self.assertEqual(
            self.client.post(f"/api/chats/{grp_id}/messages", json={"content": "Hi Alice!"}).status_code,
            201,
        )
        # Alice checks group chat -> sees Carol read "Welcome team!"
        self.client.post("/api/profile/login", json={"username": "alice_c", "passkey": "pass1"})
        alice_grp_after = self.client.get(f"/api/chats/{grp_id}/messages").json()
        self.assertEqual(alice_grp_after["messages"][0]["status"], "seen")
        self.assertIn("Carol", alice_grp_after["messages"][0]["seen_by"])

        # Alice sends image & voice messages in DM
        img_res = self.client.post(
            f"/api/chats/{dm_id}/messages",
            json={
                "content": "Screenshot check",
                "message_type": "image",
                "media_url": "data:image/png;base64,iVBORw0KGgo=",
            },
        )
        self.assertEqual(img_res.status_code, 201, img_res.text)
        self.assertEqual(img_res.json()["message"]["message_type"], "image")
        self.assertTrue(img_res.json()["message"]["media_url"].startswith("data:image/"))

        voice_res = self.client.post(
            f"/api/chats/{dm_id}/messages",
            json={
                "content": "",
                "message_type": "voice",
                "media_url": "data:audio/webm;base64,GkXfoQ==",
            },
        )
        self.assertEqual(voice_res.status_code, 201, voice_res.text)
        self.assertEqual(voice_res.json()["message"]["message_type"], "voice")
        self.assertTrue(voice_res.json()["message"]["media_url"].startswith("data:audio/"))

        bad_media = self.client.post(
            f"/api/chats/{dm_id}/messages",
            json={"content": "", "message_type": "image", "media_url": "javascript:alert(1)"},
        )
        self.assertEqual(bad_media.status_code, 400)

        # Register Dave (not friends with Carol) -> Carol (a regular member, not admin) adds Dave to group!
        self.client.post("/api/profile/logout")
        ud = self.client.post(
            "/api/profile",
            json={"name": "Dave", "username": "dave_c", "passkey": "pass4"},
        ).json()["active_profile"]
        self.client.post("/api/profile/login", json={"username": "carol_c", "passkey": "pass3"})
        added = self.client.post(
            f"/api/chats/{grp_id}/members",
            json={"username": "dave_c"},
        )
        self.assertEqual(added.status_code, 200, added.text)
        member_ids = [m["id"] for m in added.json()["room"]["members"]]
        self.assertIn(ud["id"], member_ids)

        # Non-admin Carol CANNOT remove members (403)
        forbid_rm = self.client.delete(f"/api/chats/{grp_id}/members/{ub['id']}")
        self.assertEqual(forbid_rm.status_code, 403)

        # Admin Alice CAN remove Bob from the group
        self.client.post("/api/profile/login", json={"username": "alice_c", "passkey": "pass1"})
        removed = self.client.delete(f"/api/chats/{grp_id}/members/{ub['id']}")
        self.assertEqual(removed.status_code, 200, removed.text)
        remaining_ids = [m["id"] for m in removed.json()["room"]["members"]]
        self.assertNotIn(ub["id"], remaining_ids)

        # Removed Bob can no longer view group messages
        self.client.post("/api/profile/login", json={"username": "bob_c", "passkey": "pass2"})
        self.assertEqual(self.client.get(f"/api/chats/{grp_id}/messages").status_code, 404)
        self.assertIsNotNone(ua)

    def test_hybrid_colab_proxy_fallback(self) -> None:
        import asyncio

        cfg = Settings(
            execution_mode="hybrid",
            colab_bridge_url="https://example-hidden-colab.trycloudflare.com",
            colab_bridge_secret="secret123",
            execution_timeout_seconds=10,
            max_output_chars=65536,
            database_path=self.test_db,
        )
        mocked = ExecutionResult(
            status="success",
            stdout="from-colab\n",
            stderr="",
            compile_output="",
            exit_code=0,
            duration_ms=120,
        )
        with patch("app.runner.execute_via_colab", new=AsyncMock(return_value=mocked)):
            result = asyncio.run(execute_code("python", "print('hi')", "", cfg))
            self.assertEqual(result.stdout, "from-colab\n")

        # When Colab is unreachable in hybrid mode, falls back cleanly to local execution
        with patch("app.runner.execute_via_colab", new=AsyncMock(return_value=None)):
            fallback = asyncio.run(execute_code("python", "print('from-local')", "", cfg))
            self.assertEqual(fallback.status, "success")
            self.assertEqual(fallback.stdout.strip(), "from-local")

    def _has_python_lib(self, mod_name: str) -> bool:
        import importlib.util
        from app.packages import PYTHON_LIBS_DIR

        if importlib.util.find_spec(mod_name) is not None:
            return True
        return (PYTHON_LIBS_DIR / mod_name).exists()

    def test_matplotlib_plot_capture_and_import_mappings(self) -> None:
        from app.packages import detect_missing_library

        mod, pkg = detect_missing_library(
            "python", "ModuleNotFoundError: No module named 'plt'", ""
        )
        self.assertEqual((mod, pkg), ("plt", "matplotlib"))
        _, cv_pkg = detect_missing_library(
            "python", "ImportError: No module named 'cv2'", ""
        )
        self.assertEqual(cv_pkg, "opencv-python-headless")
        _, esm_pkg = detect_missing_library(
            "javascript",
            "Error [ERR_MODULE_NOT_FOUND]: Cannot find package 'axios' imported from /tmp/main.js",
            "",
        )
        self.assertEqual(esm_pkg, "axios")

        if not self._has_python_lib("matplotlib"):
            self.skipTest("Optional matplotlib package not installed in CI")

        res = self.client.post(
            "/api/execute",
            json={
                "language": "python",
                "code": (
                    "import matplotlib.pyplot as plt\n"
                    "plt.figure(figsize=(4, 3))\n"
                    "plt.plot([1, 2, 3], [2, 5, 9])\n"
                    "plt.title('Ray Plot')\n"
                    "plt.show()\n"
                    "print('PLOT_DONE')\n"
                ),
                "stdin": "",
                "theme": "dark",
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "success")
        self.assertEqual(body["stdout"].strip(), "PLOT_DONE")
        self.assertGreaterEqual(len(body["images"]), 1)
        self.assertTrue(body["images"][0].startswith("data:image/png;base64,"))

        light_res = self.client.post(
            "/api/execute",
            json={
                "language": "python",
                "code": "import matplotlib.pyplot as plt\nplt.bar(['A', 'B'], [3, 7])\nplt.show()\n",
                "stdin": "",
                "theme": "light",
            },
        )
        self.assertEqual(light_res.status_code, 200)
        self.assertEqual(light_res.json()["status"], "success")
        self.assertGreaterEqual(len(light_res.json()["images"]), 1)

    def test_forgot_password_email_reset(self) -> None:
        created = self.client.post(
            "/api/profile",
            json={
                "name": "Maya Lin",
                "username": "maya_dev",
                "passkey": "old-pass-123",
                "email": "maya@example.com",
            },
        )
        self.assertEqual(created.status_code, 201)
        self.client.post("/api/profile/logout")

        # Unknown email returns 404
        missing = self.client.post(
            "/api/profile/forgot-password",
            json={"email": "unknown@example.com"},
        )
        self.assertEqual(missing.status_code, 404)

        # Case-insensitive email lookup issues new password & sends email (local preview fallback when SMTP unset)
        with patch("app.main.send_password_email", side_effect=lambda **kw: ("local_preview", kw["password"])):
            sent = self.client.post(
                "/api/profile/forgot-password",
                json={"email": "MAYA@example.com"},
            )
        self.assertEqual(sent.status_code, 200)
        body = sent.json()
        self.assertTrue(body["sent"])
        self.assertEqual(body["username"], "maya_dev")
        issued_pw = body["preview_password"]
        self.assertTrue(issued_pw.startswith("Ray-"))

        # Old passkey rejects, newly sent password logs in
        self.assertEqual(
            self.client.post(
                "/api/profile/login",
                json={"username": "maya_dev", "passkey": "old-pass-123"},
            ).status_code,
            401,
        )
        login_ok = self.client.post(
            "/api/profile/login",
            json={"username": "maya_dev", "passkey": issued_pw},
        )
        self.assertEqual(login_ok.status_code, 200)
        self.assertEqual(login_ok.json()["active_profile"]["username"], "maya_dev")

    def test_multi_device_sessions_and_cloud_workspace_sync(self) -> None:
        device_a = TestClient(app)
        device_b = TestClient(app)
        device_c = TestClient(app)

        # Device A signs up @alice, Device B signs up @bob concurrently
        res_a = device_a.post(
            "/api/profile",
            json={"name": "Alice", "username": "alice_cloud", "passkey": "passA1", "email": "alice@ray.dev"},
        )
        self.assertEqual(res_a.status_code, 201)
        res_b = device_b.post(
            "/api/profile",
            json={"name": "Bob", "username": "bob_cloud", "passkey": "passB1", "email": "bob@ray.dev"},
        )
        self.assertEqual(res_b.status_code, 201)

        # Sessions remain strictly isolated per device
        self.assertEqual(device_a.get("/api/profile").json()["active_profile"]["username"], "alice_cloud")
        self.assertEqual(device_b.get("/api/profile").json()["active_profile"]["username"], "bob_cloud")

        # Alice saves workspace draft & creates a project on Device A
        device_a.post(
            "/api/projects",
            json={"title": "Alice Cloud Proj", "language": "python", "code": "print('cloud')"},
        )
        saved_ws = device_a.put(
            "/api/account/workspace",
            json={
                "last_view": "editor",
                "draft_title": "Unfinished Sketch",
                "draft_language": "cpp",
                "draft_code": "int main() { return 0; }",
                "draft_stdin": "42",
                "theme": "light",
            },
        )
        self.assertEqual(saved_ws.status_code, 200)

        # Signing out Device A leaves Bob untouched on Device B
        device_a.post("/api/profile/logout")
        self.assertIsNone(device_a.get("/api/profile").json()["active_profile"])
        self.assertEqual(device_b.get("/api/profile").json()["active_profile"]["username"], "bob_cloud")

        # Alice logs in later from a brand-new Device C and retrieves all projects + workspace state
        self.assertEqual(
            device_c.post("/api/profile/login", json={"username": "alice_cloud", "passkey": "passA1"}).status_code,
            200,
        )
        ws_c = device_c.get("/api/account/workspace").json()["workspace"]
        self.assertEqual(ws_c["draft_title"], "Unfinished Sketch")
        self.assertEqual(ws_c["draft_language"], "cpp")
        self.assertEqual(ws_c["draft_code"], "int main() { return 0; }")
        self.assertEqual(ws_c["theme"], "light")
        projs_c = device_c.get("/api/projects").json()["projects"]
        self.assertEqual(len(projs_c), 1)
        self.assertEqual(projs_c[0]["title"], "Alice Cloud Proj")

    def test_secret_admin_portal_access_and_password_change(self) -> None:
        user_client = TestClient(app)
        admin_client = TestClient(app)

        # Create user & private project + chat message
        u = user_client.post(
            "/api/profile",
            json={
                "name": "Student One",
                "username": "student1",
                "passkey": "studpass",
                "email": "student1@ray.dev",
            },
        ).json()["active_profile"]
        priv = user_client.post(
            "/api/projects",
            json={
                "title": "Hidden Exam",
                "language": "python",
                "code": "print('secret')",
                "visibility": "private",
            },
        ).json()["project"]

        # Unauthenticated admin requests are rejected
        self.assertEqual(admin_client.get("/api/admin/overview").status_code, 401)
        self.assertEqual(
            admin_client.post("/api/admin/login", json={"password": "wrong"}).status_code,
            401,
        )

        # Default password 200833 unlocks Admin Portal
        self.assertEqual(
            admin_client.post("/api/admin/login", json={"password": "200833"}).status_code,
            200,
        )
        overview = admin_client.get("/api/admin/overview").json()
        self.assertEqual(overview["stats"]["total_users"], 1)
        self.assertEqual(overview["users"][0]["passkey"], "studpass")
        # Public profile endpoints must never leak the user's password.
        self.assertNotIn("passkey", user_client.get("/api/profile").json()["active_profile"])

        detail = admin_client.get(f"/api/admin/users/{u['id']}").json()
        self.assertEqual(detail["profile"]["passkey"], "studpass")
        self.assertEqual(len(detail["projects"]), 1)
        self.assertEqual(detail["projects"][0]["title"], "Hidden Exam")

        # Admin can inspect & edit even a private project
        edited = admin_client.put(
            f"/api/projects/{priv['id']}",
            json={"code": "print('mentor reviewed')"},
        )
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.json()["project"]["code"], "print('mentor reviewed')")

        # Admin can access user account directly (impersonation)
        imp = admin_client.post(f"/api/admin/impersonate/{u['id']}")
        self.assertEqual(imp.status_code, 200)
        self.assertEqual(admin_client.get("/api/profile").json()["active_profile"]["username"], "student1")

        # Change admin password from inside portal, verify old password rejected & new works
        ch = admin_client.post(
            "/api/admin/password",
            json={"current_password": "200833", "new_password": "mentor-999"},
        )
        self.assertEqual(ch.status_code, 200)
        admin_client.post("/api/admin/logout")
        self.assertEqual(
            admin_client.post("/api/admin/login", json={"password": "200833"}).status_code,
            401,
        )
        self.assertEqual(
            admin_client.post("/api/admin/login", json={"password": "mentor-999"}).status_code,
            200,
        )

    def _has_node_lib(self, pkg_name: str) -> bool:
        from app.packages import NODE_LIBS_DIR

        return (NODE_LIBS_DIR / "node_modules" / pkg_name).exists()

    def test_all_languages_and_extended_libraries(self) -> None:
        client = TestClient(app)
        langs = {item["id"]: item for item in client.get("/api/languages").json()["languages"]}
        required_langs = [
            "python",
            "cpp",
            "c",
            "java",
            "javascript",
            "typescript",
            "bash",
            "go",
            "rust",
            "ruby",
            "php",
        ]
        available_langs = [lang_id for lang_id in required_langs if langs[lang_id]["available"]]
        for baseline in ("python", "cpp", "c", "javascript", "typescript", "bash"):
            self.assertIn(baseline, available_langs, f"{baseline} should be locally available")

        has_py_extended = all(
            self._has_python_lib(m) for m in ("numpy", "pandas", "cv2", "sympy", "polars")
        )
        has_js_extended = self._has_node_lib("lodash") and self._has_node_lib("mathjs")
        has_ts_extended = self._has_node_lib("zod")

        samples = {
            "python": (
                (
                    "import numpy, pandas, cv2, sympy, polars, pydantic, fastapi\n"
                    "print('PY_OK', numpy.__name__, pandas.__name__, cv2.__name__, sympy.sqrt(16))\n"
                )
                if has_py_extended
                else (
                    "import fastapi, pydantic, math, json\n"
                    "print('PY_OK', fastapi.__name__, pydantic.__name__, int(math.sqrt(16)))\n"
                )
            ),
            "cpp": (
                "#include <iostream>\n#include <vector>\n"
                "int main(){ std::vector<int> v{1,2,3,4}; int s=0; "
                "for(int x : v) s+=x*2; "
                "std::cout << \"CPP_OK \" << s << '\\n'; }\n"
            ),
            "c": (
                "#include <stdio.h>\n#include <math.h>\n"
                "int main(){ printf(\"C_OK %.0f\\n\", sqrt(81.0)); return 0; }\n"
            ),
            "java": (
                "public class Main { public static void main(String[] args) { "
                "System.out.println(\"JAVA_OK \" + java.time.Year.now()); } }\n"
            ),
            "javascript": (
                (
                    "const _ = require('lodash'); const math = require('mathjs');\n"
                    "console.log('JS_OK', _.sum([1,2,3]), math.sqrt(25));\n"
                )
                if has_js_extended
                else "console.log('JS_OK', [1,2,3].reduce((a,b)=>a+b,0), Math.sqrt(25));\n"
            ),
            "typescript": (
                (
                    "import { z } from 'zod';\n"
                    "enum Mode { Fast = 'FAST' }\n"
                    "const Schema = z.object({ ok: z.boolean() });\n"
                    "console.log('TS_OK', Mode.Fast, Schema.parse({ ok: true }).ok);\n"
                )
                if has_ts_extended
                else (
                    "type Mode = 'FAST';\n"
                    "const mode: Mode = 'FAST';\n"
                    "const payload: { ok: boolean } = { ok: true };\n"
                    "console.log('TS_OK', mode, payload.ok);\n"
                )
            ),
            "bash": "echo 'BASH_OK'\n",
            "go": "package main\nimport \"fmt\"\nfunc main(){ fmt.Println(\"GO_OK\") }\n",
            "rust": "fn main(){ println!(\"RUST_OK\"); }\n",
            "ruby": "require 'json'\nputs 'RUBY_OK ' + JSON.generate({ok: true})\n",
            "php": "<?php echo 'PHP_OK ' . phpversion() . PHP_EOL;\n",
        }
        expected_tokens = {
            "python": "PY_OK numpy pandas cv2 4" if has_py_extended else "PY_OK fastapi pydantic 4",
            "cpp": "CPP_OK 20",
            "c": "C_OK 9",
            "java": "JAVA_OK",
            "javascript": "JS_OK 6 5",
            "typescript": "TS_OK FAST true",
            "bash": "BASH_OK",
            "go": "GO_OK",
            "rust": "RUST_OK",
            "ruby": "RUBY_OK",
            "php": "PHP_OK",
        }

        for lang_id in available_langs:
            code = samples[lang_id]
            res = client.post("/api/execute", json={"language": lang_id, "code": code})
            self.assertEqual(res.status_code, 200)
            body = res.json()
            self.assertEqual(
                body["status"],
                "success",
                f"{lang_id} failed: stderr={body.get('stderr')} compile={body.get('compile_output')}",
            )
            self.assertIn(expected_tokens[lang_id], body["stdout"])

    def test_torch_nltk_cv2_and_concurrent_execution(self) -> None:
        if not all(self._has_python_lib(m) for m in ("torch", "nltk", "cv2", "numpy")):
            self.skipTest("Optional ML/NLP/CV packages not installed in CI")
        client = TestClient(app)
        res = client.post(
            "/api/execute",
            json={
                "language": "python",
                "code": (
                    "import torch, nltk, cv2, numpy as np\n"
                    "t = torch.tensor([1.0, 2.0, 3.0])\n"
                    "tokens = nltk.word_tokenize('Ray Compiler works!')\n"
                    "frame = np.zeros((40, 40, 3), dtype=np.uint8)\n"
                    "frame[:, :] = (255, 180, 0)\n"
                    "cv2.imshow('preview', frame)\n"
                    "cv2.waitKey(1)\n"
                    "cv2.destroyAllWindows()\n"
                    "print('DL_NLP_CV', float(t.sum()), len(tokens))\n"
                ),
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "success", body.get("stderr"))
        self.assertIn("DL_NLP_CV 6.0 4", body["stdout"])
        self.assertEqual(len(body["images"]), 1)
        self.assertTrue(body["images"][0].startswith("data:image/png;base64,"))

    def test_ai_bug_finder_and_auto_debugger(self) -> None:
        client = TestClient(app)

        # Python syntax + typo + missing import detection & AI fix
        buggy_py = "if True\n    prnit(math.sqrt(16))\n"
        scan = client.post(
            "/api/debug/analyze",
            json={"language": "python", "code": buggy_py},
        )
        self.assertEqual(scan.status_code, 200)
        scan_body = scan.json()
        self.assertFalse(scan_body["clean"])
        self.assertGreaterEqual(scan_body["bug_count"], 1)

        fix = client.post(
            "/api/debug/fix",
            json={"language": "python", "code": buggy_py},
        )
        self.assertEqual(fix.status_code, 200)
        fix_body = fix.json()
        self.assertTrue(fix_body["fixed"])
        self.assertTrue(fix_body["clean"], fix_body)
        run_py = client.post(
            "/api/execute",
            json={"language": "python", "code": fix_body["fixed_code"]},
        ).json()
        self.assertEqual(run_py["status"], "success", run_py.get("stderr"))
        self.assertEqual(run_py["stdout"].strip(), "4.0")

        # C++ missing header / namespace / semicolon detection & AI fix
        buggy_cpp = "int main() {\n    cout << 42 << endl\n    return 0;\n"
        scan_cpp = client.post(
            "/api/debug/analyze",
            json={"language": "cpp", "code": buggy_cpp},
        ).json()
        self.assertFalse(scan_cpp["clean"])

        fix_cpp = client.post(
            "/api/debug/fix",
            json={"language": "cpp", "code": buggy_cpp},
        ).json()
        self.assertTrue(fix_cpp["fixed"])
        self.assertTrue(fix_cpp["clean"], fix_cpp)
        run_cpp = client.post(
            "/api/execute",
            json={"language": "cpp", "code": fix_cpp["fixed_code"]},
        ).json()
        self.assertEqual(run_cpp["status"], "success", run_cpp.get("compile_output"))
        self.assertEqual(run_cpp["stdout"].strip(), "42")

        # Advanced Deep Scan: mutable default, mutation during iteration, 'is' literal, str+int, off-by-one
        adv_py = (
            "def add_item(x, bucket=[]):\n"
            "    bucket.append(x)\n"
            "    if x is 1:\n"
            "        for v in bucket:\n"
            "            if v == 0:\n"
            "                bucket.remove(v)\n"
            "    return bucket\n"
            "items = add_item(1)\n"
            "print(items[len(items)])\n"
            "print('Count: ' + 3)\n"
        )
        adv_scan = client.post(
            "/api/debug/analyze",
            json={"language": "python", "code": adv_py, "mode": "deep"},
        ).json()
        self.assertFalse(adv_scan["clean"])
        self.assertLess(adv_scan["score"], 60)
        kinds = {b["kind"] for b in adv_scan["bugs"]}
        self.assertIn("Mutable Default", kinds)
        self.assertIn("Identity vs Equality", kinds)
        self.assertIn("Mutation During Iteration", kinds)
        self.assertIn("IndexError (Off-by-One)", kinds)
        self.assertIn("TypeError (str + number)", kinds)
        self.assertTrue(all("code_snippet" in b and "category" in b for b in adv_scan["bugs"]))

        # Multi-pass AI auto-debug repairs all of them + emits diff hunks & executes cleanly
        adv_fix = client.post(
            "/api/debug/fix",
            json={"language": "python", "code": adv_py, "mode": "deep"},
        ).json()
        self.assertTrue(adv_fix["fixed"])
        self.assertTrue(adv_fix["verified_clean"], adv_fix)
        self.assertGreaterEqual(adv_fix["score_after"], 95)
        self.assertTrue(adv_fix["diff_hunks"])
        self.assertTrue(adv_fix["changed_lines"])
        self.assertEqual(adv_fix["confidence"], "high")
        run_adv = client.post(
            "/api/execute",
            json={"language": "python", "code": adv_fix["fixed_code"]},
        ).json()
        self.assertEqual(run_adv["status"], "success", run_adv.get("stderr"))
        self.assertIn("1\nCount: 3", run_adv["stdout"])

        # Targeted single-bug fix leaves other bugs untouched
        targeted_py = "def f(a=[]):\n    return a\nx = 'n=' + 2\n"
        t_scan = client.post("/api/debug/analyze", json={"language": "python", "code": targeted_py}).json()
        str_bug = next(b for b in t_scan["bugs"] if b["kind"] == "TypeError (str + number)")
        t_fix = client.post(
            "/api/debug/fix",
            json={"language": "python", "code": targeted_py, "bug_ids": [str_bug["id"]]},
        ).json()
        self.assertIn("str(2)", t_fix["fixed_code"])
        self.assertIn("a=[]", t_fix["fixed_code"])

        # Non-Python deep heuristics & fix (assignment in if condition & off-by-one loop bound)
        js_buggy = "const arr = [1, 2, 3];\nlet x = 0;\nif (x = 3) {\n  for (let i = 0; i <= arr.length; i++) {}\n}\n"
        js_scan = client.post("/api/debug/analyze", json={"language": "javascript", "code": js_buggy}).json()
        js_kinds = {b["kind"] for b in js_scan["bugs"]}
        self.assertIn("Assignment in Condition", js_kinds)
        self.assertIn("Off-by-One Loop Bound", js_kinds)
        js_fix = client.post("/api/debug/fix", json={"language": "javascript", "code": js_buggy}).json()
        self.assertTrue(js_fix["fixed"])
        self.assertTrue(js_fix["clean"], js_fix)
        self.assertIn("if (x == 3)", js_fix["fixed_code"])
        self.assertIn("i < arr.length", js_fix["fixed_code"])

        # Exhaustive every-bug scan (multiple syntax errors + downstream semantic/runtime bugs + dry-run crashes)
        multi_bug_py = (
            "def calc(val):\n"
            "    unused_tmp = 99\n"
            "    if val = 1\n"
            "        ages = {'alice': 20}\n"
            "        arr = [10, 20]\n"
            "        denom = 0\n"
            "        x = 5 / denom\n"
            "        print('Age: ' + val + str(x))\n"
            "        print(ages['missing'])\n"
            "        print(arr[4])\n"
            "    return\n"
            "for i in range(2)\n"
            "    calc(1)\n"
        )
        multi_scan = client.post(
            "/api/debug/analyze",
            json={"language": "python", "code": multi_bug_py, "mode": "deep"},
        ).json()
        multi_kinds = {b["kind"] for b in multi_scan["bugs"]}
        self.assertFalse(multi_scan["clean"])
        self.assertGreaterEqual(multi_scan["bug_count"], 5)
        self.assertTrue(any("Syntax" in k or "Error" in k for k in multi_kinds), multi_scan)
        self.assertIn("ZeroDivisionError", multi_kinds)
        self.assertIn("TypeError (str + number)", multi_kinds)
        self.assertIn("KeyError (Missing Key)", multi_kinds)
        self.assertIn("IndexError (Out of Bounds)", multi_kinds)

        # Pressing Debug fixes every problem cleanly to 0 remaining bugs & runnable output
        multi_fix = client.post(
            "/api/debug/fix",
            json={"language": "python", "code": multi_bug_py, "mode": "deep"},
        ).json()
        self.assertTrue(multi_fix["clean"], multi_fix)
        self.assertEqual(multi_fix["remaining_count"], 0)
        self.assertEqual(multi_fix["score_after"], 100)
        run_multi = client.post(
            "/api/execute",
            json={"language": "python", "code": multi_fix["fixed_code"]},
        ).json()
        self.assertEqual(run_multi["status"], "success", run_multi.get("stderr"))
        self.assertIn("Age: 1", run_multi["stdout"])

        # HTML execution + Bug Finder + Auto-Debugger
        html_buggy = '<html><body><div><img src="pic.png"></body></html>\n'
        html_scan = client.post(
            "/api/debug/analyze",
            json={"language": "html", "code": html_buggy, "mode": "deep"},
        ).json()
        html_kinds = {b["kind"] for b in html_scan["bugs"]}
        self.assertFalse(html_scan["clean"])
        self.assertIn("Missing Image Alt", html_kinds)
        self.assertIn("Unclosed HTML Tag", html_kinds)
        self.assertIn("Missing DOCTYPE", html_kinds)

        html_fix = client.post(
            "/api/debug/fix",
            json={"language": "html", "code": html_buggy, "mode": "deep"},
        ).json()
        self.assertTrue(html_fix["clean"], html_fix)
        self.assertIn("<!DOCTYPE html>", html_fix["fixed_code"])
        self.assertIn("</div>", html_fix["fixed_code"])
        self.assertIn("alt=", html_fix["fixed_code"])

        html_run = client.post(
            "/api/execute",
            json={"language": "html", "code": html_fix["fixed_code"]},
        ).json()
        self.assertEqual(html_run["status"], "success")
        self.assertIn("<!DOCTYPE html>", html_run["html_preview"])

        # Empty editor detection across Find Bugs, AI Debugger, and Execute (output)
        empty_scan = client.post(
            "/api/debug/analyze",
            json={"language": "python", "code": "   \n  "},
        ).json()
        self.assertFalse(empty_scan["clean"])
        self.assertEqual(empty_scan["bug_count"], 1)
        self.assertEqual(empty_scan["bugs"][0]["kind"], "Empty Editor / No Code")

        empty_debug = client.post(
            "/api/debug/fix",
            json={"language": "python", "code": ""},
        ).json()
        self.assertFalse(empty_debug["clean"])
        self.assertFalse(empty_debug["fixed"])
        self.assertIn("No code detected", empty_debug["explanation"])
        self.assertEqual(empty_debug["remaining_count"], 1)

        empty_exec = client.post(
            "/api/execute",
            json={"language": "python", "code": "   "},
        ).json()
        self.assertEqual(empty_exec["status"], "runtime_error")
        self.assertIn("No code detected", empty_exec["stderr"])

    def test_profile_avatar_image_formats_and_validation(self) -> None:
        png_data = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        created = self.client.post(
            "/api/profile",
            json={
                "name": "Photo User",
                "username": "photouser",
                "passkey": "pass123",
                "email": "photo@example.com",
                "avatar_image": png_data,
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        prof = created.json()["active_profile"]
        self.assertEqual(prof["avatar_image"], png_data)

        for mime in ("image/jpeg", "image/webp", "image/gif", "image/svg+xml", "image/bmp", "image/heic"):
            sample = f"data:{mime};base64,AAAA"
            upd = self.client.put(
                f"/api/profile/{prof['id']}",
                json={"avatar_image": sample},
            )
            self.assertEqual(upd.status_code, 200, upd.text)
            self.assertEqual(upd.json()["active_profile"]["avatar_image"], sample)

        # Reject non-image URIs cleanly
        bad = self.client.put(
            f"/api/profile/{prof['id']}",
            json={"avatar_image": "javascript:alert(1)"},
        )
        self.assertEqual(bad.status_code, 400)

        # Clear photo cleanly
        cleared = self.client.put(
            f"/api/profile/{prof['id']}",
            json={"avatar_image": ""},
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertEqual(cleared.json()["active_profile"]["avatar_image"], "")

    def test_account_switching_via_session_tokens(self) -> None:
        acc1 = self.client.post(
            "/api/profile",
            json={
                "name": "Switch Alpha",
                "username": "switch_alpha",
                "passkey": "alpha123",
                "preferred_language": "python",
            },
        )
        self.assertEqual(acc1.status_code, 201)
        token1 = acc1.json()["session_token"]
        self.client.post(
            "/api/projects",
            json={"title": "Alpha Script", "language": "python", "code": "print('alpha')"},
        )

        acc2 = self.client.post(
            "/api/profile",
            json={
                "name": "Switch Beta",
                "username": "switch_beta",
                "passkey": "beta1234",
                "preferred_language": "javascript",
            },
        )
        self.assertEqual(acc2.status_code, 201)
        token2 = acc2.json()["session_token"]
        self.client.post(
            "/api/projects",
            json={"title": "Beta Script", "language": "javascript", "code": "console.log('beta')"},
        )

        # Currently signed in as Beta
        cur = self.client.get("/api/profile").json()
        self.assertEqual(cur["active_profile"]["username"], "switch_beta")
        beta_titles = [p["title"] for p in self.client.get("/api/projects").json()["projects"]]
        self.assertEqual(beta_titles, ["Beta Script"])

        # Switch back to Alpha using saved session_token (no password re-entry needed)
        sw1 = self.client.post("/api/profile/switch", json={"session_token": token1})
        self.assertEqual(sw1.status_code, 200, sw1.text)
        self.assertEqual(sw1.json()["active_profile"]["username"], "switch_alpha")
        self.assertEqual(self.client.get("/api/profile").json()["active_profile"]["username"], "switch_alpha")
        alpha_titles = [p["title"] for p in self.client.get("/api/projects").json()["projects"]]
        self.assertEqual(alpha_titles, ["Alpha Script"])

        # Sign out Alpha -> revokes token1, but token2 remains valid
        self.client.post("/api/profile/logout")
        self.assertEqual(
            self.client.post("/api/profile/switch", json={"session_token": token1}).status_code,
            401,
        )
        sw2 = self.client.post("/api/profile/switch", json={"session_token": token2})
        self.assertEqual(sw2.status_code, 200)
        self.assertEqual(sw2.json()["active_profile"]["username"], "switch_beta")

        # Reject forged / unknown session tokens
        self.assertEqual(
            self.client.post("/api/profile/switch", json={"session_token": "forged-token"}).status_code,
            401,
        )

    def test_notifications_reminder_dot_tracking(self) -> None:
        # Signed-out state returns zero notifications safely
        signed_out = self.client.get("/api/notifications")
        self.assertEqual(signed_out.status_code, 200)
        self.assertFalse(signed_out.json()["has_notifications"])

        a = self.client.post(
            "/api/profile",
            json={"name": "Notify A", "username": "notify_a", "passkey": "pass1234"},
        ).json()
        tok_a = a["session_token"]
        id_a = a["active_profile"]["id"]

        b = self.client.post(
            "/api/profile",
            json={"name": "Notify B", "username": "notify_b", "passkey": "pass1234"},
        ).json()
        tok_b = b["session_token"]
        id_b = b["active_profile"]["id"]

        # B sends friend request to A -> A sees 1 incoming friend request
        self.client.post("/api/friends/request", json={"username": "notify_a"})
        self.client.post("/api/profile/switch", json={"session_token": tok_a})
        n_a1 = self.client.get("/api/notifications").json()
        self.assertEqual(n_a1["incoming_friend_requests"], 1)
        self.assertEqual(n_a1["unread_messages"], 0)
        self.assertTrue(n_a1["has_notifications"])

        # A accepts friend request -> request clears cleanly
        req_id = self.client.get("/api/friends").json()["requests"][0]["request_id"]
        self.client.post(f"/api/friends/requests/{req_id}/accept")
        n_a2 = self.client.get("/api/notifications").json()
        self.assertFalse(n_a2["has_notifications"])

        # B opens direct chat and sends a message -> A sees 1 unread message and room unread_count=1
        self.client.post("/api/profile/switch", json={"session_token": tok_b})
        room_id = self.client.post("/api/chats/direct", json={"friend_id": id_a}).json()["room"]["id"]
        self.client.post(f"/api/chats/{room_id}/messages", json={"content": "Ping from B!"})

        # B should have 0 unread for own message
        self.assertEqual(self.client.get("/api/notifications").json()["unread_messages"], 0)

        # Switch to A -> has 1 unread message before opening chat
        self.client.post("/api/profile/switch", json={"session_token": tok_a})
        n_a3 = self.client.get("/api/notifications").json()
        self.assertEqual(n_a3["unread_messages"], 1)
        self.assertTrue(n_a3["has_notifications"])
        rooms_a = self.client.get("/api/chats").json()["rooms"]
        self.assertEqual(rooms_a[0]["unread_count"], 1)

        # Opening the chat room clears unread_messages and unread_count to 0
        self.client.get(f"/api/chats/{room_id}/messages")
        n_a4 = self.client.get("/api/notifications").json()
        self.assertEqual(n_a4["unread_messages"], 0)
        self.assertFalse(n_a4["has_notifications"])
        self.assertEqual(self.client.get("/api/chats").json()["rooms"][0]["unread_count"], 0)

    def test_interactive_websocket_stream_and_turtle_visuals(self) -> None:
        # 1) Multi-turn interactive loop via WebSocket /api/ws/execute
        interactive_code = (
            "for i in range(2):\n"
            "    val = input(f'Ask {i}: ')\n"
            "    print(f'Reply {i} -> {val}', flush=True)\n"
        )
        with self.client.websocket_connect("/api/ws/execute") as ws:
            ws.send_json({
                "type": "start",
                "language": "python",
                "code": interactive_code,
                "stdin": "",
                "theme": "dark",
            })
            seen_chunks: list[str] = []
            sent_first = False
            sent_second = False
            done_result = None
            while True:
                msg = ws.receive_json()
                if msg.get("type") == "chunk":
                    seen_chunks.append(msg.get("text", ""))
                    combined = "".join(seen_chunks)
                    if not sent_first and "Ask 0:" in combined:
                        ws.send_json({"type": "stdin", "data": "Alpha\n"})
                        sent_first = True
                    if not sent_second and "Ask 1:" in combined:
                        ws.send_json({"type": "stdin", "data": "Beta\n"})
                        sent_second = True
                elif msg.get("type") == "done":
                    done_result = msg["result"]
                    break
            self.assertIsNotNone(done_result)
            self.assertEqual(done_result["status"], "success", done_result)
            self.assertIn("Reply 0 -> Alpha", done_result["stdout"])
            self.assertIn("Reply 1 -> Beta", done_result["stdout"])

        # 2) Headless Turtle Graphics captures crisp PNG image without blocking on done()
        turtle_res = self.client.post(
            "/api/execute",
            json={
                "language": "python",
                "code": (
                    "import turtle\n"
                    "t = turtle.Turtle()\n"
                    "t.pencolor('#22d3ee')\n"
                    "for _ in range(4):\n"
                    "    t.forward(80)\n"
                    "    t.right(90)\n"
                    "turtle.done()\n"
                    "print('TURTLE_OK')\n"
                ),
                "stdin": "",
                "theme": "dark",
            },
        )
        self.assertEqual(turtle_res.status_code, 200)
        tbody = turtle_res.json()
        self.assertEqual(tbody["status"], "success", tbody.get("stderr"))
        self.assertEqual(tbody["stdout"].strip(), "TURTLE_OK")
        if self._has_python_lib("matplotlib"):
            self.assertGreaterEqual(len(tbody["images"]), 1)
            self.assertTrue(tbody["images"][0].startswith("data:image/png;base64,"))

        # 3) Multi-class Java entry detection when helper class appears before class containing main()
        from app.runner import _detect_java_classname

        java_multi = (
            "class Helper { static int sq(int x) { return x * x; } }\n"
            "class AppRunner {\n"
            "    public static void main(String[] args) { System.out.println(Helper.sq(6)); }\n"
            "}\n"
        )
        self.assertEqual(_detect_java_classname(java_multi), "AppRunner")

    def test_chat_reply_edit_copy_forward_unsend_and_delete_whole_chat(self) -> None:
        alice_c = TestClient(app)
        bob_c = TestClient(app)
        carol_c = TestClient(app)

        alice = alice_c.post("/api/profile", json={"name": "Alice", "username": "alice_chat_x", "passkey": "pass1111"}).json()["active_profile"]
        bob = bob_c.post("/api/profile", json={"name": "Bob", "username": "bob_chat_x", "passkey": "pass2222"}).json()["active_profile"]
        carol = carol_c.post("/api/profile", json={"name": "Carol", "username": "carol_chat_x", "passkey": "pass3333"}).json()["active_profile"]

        # Become friends: Alice <-> Bob, Bob <-> Carol
        alice_c.post("/api/friends/request", json={"username": "bob_chat_x"})
        for req in bob_c.get("/api/friends").json()["requests"]:
            bob_c.post(f"/api/friends/requests/{req['request_id']}/accept")
        bob_c.post("/api/friends/request", json={"username": "carol_chat_x"})
        for req in carol_c.get("/api/friends").json()["requests"]:
            carol_c.post(f"/api/friends/requests/{req['request_id']}/accept")

        # Open DM Alice <-> Bob
        dm_room = alice_c.post("/api/chats/direct", json={"friend_id": bob["id"]}).json()["room"]
        room_id = dm_room["id"]

        # Send text + voice message
        txt_msg = alice_c.post(
            f"/api/chats/{room_id}/messages",
            json={"content": "Hello Bob original"},
        ).json()["message"]
        voice_data = "data:audio/webm;base64,GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQRChYECGFOAZwEAAAAAAA=="
        voice_msg = bob_c.post(
            f"/api/chats/{room_id}/messages",
            json={"content": "Voice greeting", "message_type": "voice", "media_url": voice_data},
        ).json()["message"]

        # Reply to voice message
        reply_msg = alice_c.post(
            f"/api/chats/{room_id}/messages",
            json={"content": "Heard your voice note!", "reply_to_id": voice_msg["id"]},
        ).json()["message"]
        self.assertEqual(reply_msg["reply_to_id"], voice_msg["id"])
        self.assertEqual(reply_msg["reply_to_sender"], "Bob")
        self.assertEqual(reply_msg["reply_to_type"], "voice")

        # Edit Alice's text message (Bob forbidden, Alice succeeds)
        forb_edit = bob_c.patch(
            f"/api/chats/{room_id}/messages/{txt_msg['id']}",
            json={"content": "Hacked"},
        )
        self.assertEqual(forb_edit.status_code, 403)
        edited = alice_c.patch(
            f"/api/chats/{room_id}/messages/{txt_msg['id']}",
            json={"content": "Hello Bob edited"},
        ).json()["message"]
        self.assertTrue(edited["is_edited"])
        self.assertEqual(edited["content"], "Hello Bob edited")

        # Forward BOTH edited text AND voice message from Bob -> Carol (creates/uses DM cleanly)
        fwd_txt = bob_c.post(
            f"/api/chats/messages/{txt_msg['id']}/forward",
            json={"target_friend_ids": [carol["id"]]},
        )
        self.assertEqual(fwd_txt.status_code, 200, fwd_txt.text)
        self.assertTrue(fwd_txt.json()["forwarded"][0]["is_forwarded"])
        self.assertEqual(fwd_txt.json()["forwarded"][0]["content"], "Hello Bob edited")

        carol_dm_id = fwd_txt.json()["forwarded"][0]["room_id"]
        fwd_voice = bob_c.post(
            f"/api/chats/messages/{voice_msg['id']}/forward",
            json={"target_room_ids": [carol_dm_id]},
        )
        self.assertEqual(fwd_voice.status_code, 200, fwd_voice.text)
        carol_msgs = carol_c.get(f"/api/chats/{carol_dm_id}/messages").json()["messages"]
        self.assertEqual(len(carol_msgs), 2)
        self.assertTrue(all(m["is_forwarded"] for m in carol_msgs))
        self.assertEqual(carol_msgs[1]["message_type"], "voice")
        self.assertEqual(carol_msgs[1]["media_url"], voice_data)

        # Unsend Alice's text message (Bob forbidden, Alice succeeds)
        forb_unsend = bob_c.delete(f"/api/chats/{room_id}/messages/{txt_msg['id']}")
        self.assertEqual(forb_unsend.status_code, 403)
        unsend_res = alice_c.delete(f"/api/chats/{room_id}/messages/{txt_msg['id']}")
        self.assertEqual(unsend_res.status_code, 200)
        remaining_ids = [m["id"] for m in unsend_res.json()["messages"]]
        self.assertNotIn(txt_msg["id"], remaining_ids)

        # Anyone in the chat (here Bob, not Alice who opened it) can delete the whole chat
        del_room = bob_c.delete(f"/api/chats/{room_id}")
        self.assertEqual(del_room.status_code, 200)
        self.assertEqual(del_room.json()["deleted_room_id"], room_id)
        self.assertEqual(alice_c.get(f"/api/chats/{room_id}/messages").status_code, 404)
        self.assertNotIn(room_id, [r["id"] for r in alice_c.get("/api/chats").json()["rooms"]])
        self.assertNotIn(room_id, [r["id"] for r in bob_c.get("/api/chats").json()["rooms"]])

        # Group leave flow: cannot leave 1-on-1 DM (400); admin leaving transfers ownership; last member deletes empty group
        bad_dm_leave = bob_c.post(f"/api/chats/{carol_dm_id}/leave")
        self.assertEqual(bad_dm_leave.status_code, 400)

        grp = bob_c.post(
            "/api/chats/group",
            json={"name": "Leave Test Group", "member_ids": [alice["id"], carol["id"]]},
        ).json()["room"]
        grp_id = grp["id"]

        # Bob (admin/creator) leaves -> ownership transfers cleanly to next remaining member
        bob_leave = bob_c.post(f"/api/chats/{grp_id}/leave")
        self.assertEqual(bob_leave.status_code, 200, bob_leave.text)
        self.assertFalse(bob_leave.json()["deleted_empty"])
        new_admin = bob_leave.json()["new_admin_id"]
        self.assertIn(new_admin, {alice["id"], carol["id"]})
        self.assertNotIn(grp_id, [r["id"] for r in bob_c.get("/api/chats").json()["rooms"]])
        self.assertEqual(bob_c.get(f"/api/chats/{grp_id}/messages").status_code, 403 if False else 404)

        # Carol leaves -> Alice remains as sole member
        carol_leave = carol_c.post(f"/api/chats/{grp_id}/leave")
        self.assertEqual(carol_leave.status_code, 200)
        self.assertFalse(carol_leave.json()["deleted_empty"])

        # Alice (last member) leaves -> empty group is deleted cleanly
        alice_leave = alice_c.post(f"/api/chats/{grp_id}/leave")
        self.assertEqual(alice_leave.status_code, 200)
        self.assertTrue(alice_leave.json()["deleted_empty"])
        self.assertIsNone(alice_leave.json()["new_admin_id"])

        # Pin chat + Pin/Unpin messages (text, voice, image)
        dm2 = alice_c.post("/api/chats/direct", json={"friend_id": bob["id"]}).json()["room"]
        dm2_id = dm2["id"]
        # Create second room (group) that becomes most recently updated
        grp2 = bob_c.post(
            "/api/chats/group",
            json={"name": "Second Pin Group", "member_ids": [alice["id"], carol["id"]]},
        ).json()["room"]
        grp2_id = grp2["id"]
        bob_c.post(f"/api/chats/{grp2_id}/messages", json={"content": "Newest group ping"})

        # Pin the older DM for Alice -> DM moves to top for Alice, stays second for Bob
        pin_dm = alice_c.post(f"/api/chats/{dm2_id}/pin", json={"pinned": True})
        self.assertEqual(pin_dm.status_code, 200, pin_dm.text)
        self.assertTrue(pin_dm.json()["is_pinned"])
        alice_rooms = alice_c.get("/api/chats").json()["rooms"]
        self.assertEqual(alice_rooms[0]["id"], dm2_id)
        self.assertTrue(alice_rooms[0]["is_pinned"])
        bob_rooms = bob_c.get("/api/chats").json()["rooms"]
        self.assertEqual(bob_rooms[0]["id"], grp2_id)
        self.assertFalse(next(r for r in bob_rooms if r["id"] == dm2_id)["is_pinned"])

        # Send text, voice, and image messages in DM2 and pin all 3 types
        p_txt = alice_c.post(f"/api/chats/{dm2_id}/messages", json={"content": "Pinned announcement"}).json()["message"]
        p_voice = bob_c.post(
            f"/api/chats/{dm2_id}/messages",
            json={"content": "Voice pin", "message_type": "voice", "media_url": voice_data},
        ).json()["message"]
        img_data = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        p_img = alice_c.post(
            f"/api/chats/{dm2_id}/messages",
            json={"content": "Pinned diagram", "message_type": "image", "media_url": img_data},
        ).json()["message"]

        for target_id in (p_txt["id"], p_voice["id"], p_img["id"]):
            pin_res = bob_c.post(f"/api/chats/{dm2_id}/messages/{target_id}/pin", json={})
            self.assertEqual(pin_res.status_code, 200, pin_res.text)
            self.assertTrue(pin_res.json()["message"]["is_pinned"])
            self.assertEqual(pin_res.json()["message"]["pinned_by"], bob["id"])

        dm2_msgs = alice_c.get(f"/api/chats/{dm2_id}/messages").json()["messages"]
        self.assertEqual(sum(1 for m in dm2_msgs if m.get("is_pinned")), 3)

        # Unpin voice message and unpin room
        unpin_voice = alice_c.post(f"/api/chats/{dm2_id}/messages/{p_voice['id']}/pin", json={"pinned": False})
        self.assertEqual(unpin_voice.status_code, 200)
        self.assertFalse(unpin_voice.json()["message"]["is_pinned"])
        unpin_dm = alice_c.post(f"/api/chats/{dm2_id}/pin", json={"pinned": False})
        self.assertEqual(unpin_dm.status_code, 200)
        self.assertFalse(unpin_dm.json()["is_pinned"])

        # Clear all chat messages (keeps room intact cleanly)
        clear_res = bob_c.delete(f"/api/chats/{dm2_id}/messages")
        self.assertEqual(clear_res.status_code, 200, clear_res.text)
        self.assertGreaterEqual(clear_res.json()["deleted_count"], 3)
        self.assertEqual(clear_res.json()["messages"], [])
        self.assertEqual(alice_c.get(f"/api/chats/{dm2_id}/messages").json()["messages"], [])
        self.assertIn(dm2_id, [r["id"] for r in alice_c.get("/api/chats").json()["rooms"]])

    def test_html_libraries_and_modules_catalog_and_install(self) -> None:
        res = self.client.get("/api/packages?language=html")
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertTrue(body["supports_install"])
        by_pkg = {item["package"]: item for item in body["packages"]}
        for builtin_mod in ("html5", "css3", "dom", "es-modules", "canvas-webgl", "web-components", "web-audio"):
            self.assertIn(builtin_mod, by_pkg)
            self.assertTrue(by_pkg[builtin_mod]["builtin"])
            self.assertTrue(by_pkg[builtin_mod]["installed"])

        for web_lib in ("tailwindcss", "bootstrap", "chart.js", "three", "gsap", "lucide", "alpinejs", "htmx.org", "vue", "react", "marked"):
            self.assertIn(web_lib, by_pkg)
            self.assertIn("<", by_pkg[web_lib].get("snippet") or "")

        builtin_res = self.client.post(
            "/api/packages/install",
            json={"language": "html", "package": "html5"},
        )
        self.assertEqual(builtin_res.status_code, 200, builtin_res.text)
        self.assertIn("built into HTML5", builtin_res.json()["message"])

        with patch("app.main.install_package", new=AsyncMock(return_value=(True, "Loaded 'chart.js' successfully."))):
            inst_res = self.client.post(
                "/api/packages/install",
                json={"language": "html", "package": "chart.js"},
            )
            self.assertEqual(inst_res.status_code, 200, inst_res.text)
            self.assertTrue(inst_res.json()["installed"])

        with patch(
            "app.main.install_all_packages",
            new=AsyncMock(return_value=(True, "Loaded all html libraries and modules successfully.")),
        ):
            bulk_res = self.client.post(
                "/api/packages/install-all",
                json={"language": "html"},
            )
            self.assertEqual(bulk_res.status_code, 200, bulk_res.text)
            self.assertTrue(bulk_res.json()["installed"])

        unsupported_bulk = self.client.post(
            "/api/packages/install-all",
            json={"language": "bash"},
        )
        self.assertEqual(unsupported_bulk.status_code, 400)

        # Path traversal outside node_modules must return 404
        traversal = self.client.get("/api/html/vendor/../../secret.txt")
        self.assertEqual(traversal.status_code, 404)

    def test_java_cpp_c_go_php_library_loading_and_runner_wiring(self) -> None:
        from app import packages as pkg_mod
        from app import runner as runner_mod
        from app.languages import LANGUAGES

        for lang_id, expected_pkg in (
            ("java", "com.google.code.gson:gson"),
            ("cpp", "nlohmann/json"),
            ("c", "uthash"),
            ("go", "github.com/google/uuid"),
            ("php", "ramsey/uuid"),
        ):
            res = self.client.get(f"/api/packages?language={lang_id}")
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            self.assertTrue(body["supports_install"], f"{lang_id} should support install")
            by_pkg = {item["package"]: item for item in body["packages"]}
            self.assertIn(expected_pkg, by_pkg)

        # Missing library auto-detection for Java, C++, C, Go
        self.assertEqual(
            pkg_mod.detect_missing_library("java", "", "Main.java:1: error: package com.google.gson does not exist"),
            ("com.google.gson", "com.google.code.gson:gson"),
        )
        self.assertEqual(
            pkg_mod.detect_missing_library("cpp", "", "main.cpp:1:10: fatal error: nlohmann/json.hpp: No such file or directory"),
            ("nlohmann/json.hpp", "nlohmann/json"),
        )
        self.assertEqual(
            pkg_mod.detect_missing_library("c", "", "main.c:1:10: fatal error: uthash.h: No such file or directory"),
            ("uthash.h", "uthash"),
        )
        self.assertEqual(
            pkg_mod.detect_missing_library("go", "main.go:4:2: package github.com/google/uuid is not in std", ""),
            ("github.com/google/uuid", "github.com/google/uuid"),
        )

        # Verify runner classpath/include/autoload/go.mod wiring in isolated temp dirs
        with tempfile.TemporaryDirectory() as tmp_libs, tempfile.TemporaryDirectory() as tmp_work:
            libs_root = Path(tmp_libs)
            workdir = Path(tmp_work)
            java_dir = libs_root / "java"
            cpp_dir = libs_root / "cpp"
            go_ws = libs_root / "go" / "workspace"
            php_dir = libs_root / "php"
            java_dir.mkdir(parents=True)
            cpp_dir.mkdir(parents=True)
            go_ws.mkdir(parents=True)
            (php_dir / "vendor").mkdir(parents=True)
            (java_dir / "gson-2.11.0.jar").write_bytes(b"PK")
            (go_ws / "go.mod").write_text("module ray_user_code\n\ngo 1.21\n", encoding="utf-8")
            (php_dir / "vendor" / "autoload.php").write_text("<?php\n", encoding="utf-8")

            with (
                patch.object(runner_mod, "JAVA_LIBS_DIR", java_dir),
                patch.object(runner_mod, "CPP_INCLUDE_DIR", cpp_dir),
                patch.object(runner_mod, "GO_WORKSPACE_DIR", go_ws),
                patch.object(runner_mod, "PHP_LIBS_DIR", php_dir),
            ):
                _j_src, j_comp, j_run = runner_mod._resolve_commands(
                    LANGUAGES["java"], workdir, "public class Main {}"
                )
                self.assertIsNotNone(j_comp)
                self.assertIn("-cp", j_comp)
                self.assertTrue(any(str(java_dir) in part for part in j_comp))
                self.assertIn("-cp", j_run)
                self.assertTrue(any(str(java_dir) in part for part in j_run))

                _c_src, c_comp, _c_run = runner_mod._resolve_commands(
                    LANGUAGES["c"], workdir, "int main(void){return 0;}"
                )
                self.assertIsNotNone(c_comp)
                self.assertIn(f"-I{cpp_dir}", c_comp)

                _p_src, _p_comp, p_run = runner_mod._resolve_commands(
                    LANGUAGES["php"], workdir, "<?php echo 1;"
                )
                self.assertIn(f"auto_prepend_file={php_dir / 'vendor' / 'autoload.php'}", p_run)

                runner_mod._prepare_workdir_links("go", workdir, 'import "fmt"')
                self.assertFalse((workdir / "go.mod").exists())
                runner_mod._prepare_workdir_links("go", workdir, 'import "github.com/google/uuid"')
                self.assertTrue((workdir / "go.mod").is_file())
                runner_mod._prepare_workdir_links("php", workdir)
                self.assertTrue((workdir / "vendor").exists())

    def test_complex_execution_esm_java_pkg_clinking_autoinstall_and_timeout(self) -> None:
        from app import packages as pkg_mod
        from app import runner as runner_mod
        from app.languages import LANGUAGES

        # 1. JS ESM + top-level await executes cleanly using .mjs and receives CLI args
        esm_res = self.client.post(
            "/api/execute",
            json={
                "language": "javascript",
                "code": (
                    "import path from 'node:path';\n"
                    "const val = await Promise.resolve(path.basename('/a/b/ok'));\n"
                    "console.log('ESM_OK', val, process.argv.slice(2).join(','));\n"
                ),
                "args": ["--mode", "heavy"],
            },
        )
        self.assertEqual(esm_res.status_code, 200, esm_res.text)
        esm_body = esm_res.json()
        self.assertEqual(esm_body["status"], "success", esm_body)
        self.assertIn("ESM_OK ok --mode,heavy", esm_body["stdout"])

        # 2. Java package declaration + -d workdir + FQCN class invocation
        with tempfile.TemporaryDirectory() as tmp_dir:
            wdir = Path(tmp_dir)
            j_src, j_comp, j_run = runner_mod._resolve_commands(
                LANGUAGES["java"],
                wdir,
                "package com.ray.demo;\npublic class App {\n  public static void main(String[] a){}\n}\n",
                args=["hello"],
            )
            self.assertEqual(j_src.name, "App.java")
            self.assertIn("-d", j_comp)
            self.assertIn("com.ray.demo.App", j_run)
            self.assertEqual(j_run[-1], "hello")

            # 3. C/C++ automatic system library linking from #include headers
            _c_src, cpp_comp, cpp_run = runner_mod._resolve_commands(
                LANGUAGES["cpp"],
                wdir,
                "#include <sqlite3.h>\n#include <openssl/sha.h>\n#include <curl/curl.h>\n#include <zlib.h>\nint main(){return 0;}\n",
                args=["arg1"],
            )
            for flag in ("-lsqlite3", "-lssl", "-lcrypto", "-lcurl", "-lz"):
                self.assertIn(flag, cpp_comp)
            self.assertEqual(cpp_run[-1], "arg1")

        # 4. Adaptive heavy-workload timeout boost
        self.assertEqual(runner_mod._resolve_effective_timeout("python", "print(1)", 30, None), 30)
        self.assertEqual(
            runner_mod._resolve_effective_timeout("python", "import torch\nprint(torch.__version__)", 30, None),
            120,
        )
        self.assertEqual(runner_mod._resolve_effective_timeout("python", "print(1)", 30, 180), 180)

        # 5. Expanded PHP & Eigen missing-library detection
        self.assertEqual(
            pkg_mod.detect_missing_library("php", 'Fatal error: Uncaught Error: Class "Parsedown" not found', ""),
            ("Parsedown", "erusev/parsedown"),
        )
        self.assertEqual(
            pkg_mod.detect_missing_library("cpp", "", "fatal error: Eigen/Dense: No such file or directory"),
            ("Eigen/Dense", "eigen"),
        )

        # 6. auto_install=True automatically installs missing package & retries cleanly
        first_fail = runner_mod.ExecutionResult(
            status="runtime_error",
            stdout="",
            stderr="ModuleNotFoundError: No module named 'fake_pkg'",
            compile_output="",
            exit_code=1,
            duration_ms=12,
            missing_library="fake_pkg",
            missing_package="fake-pkg",
        )
        second_ok = runner_mod.ExecutionResult(
            status="success",
            stdout="AUTO_OK\n",
            stderr="",
            compile_output="",
            exit_code=0,
            duration_ms=15,
        )
        with (
            patch("app.runner.execute_local", side_effect=[first_fail, second_ok]),
            patch("app.runner.install_package", new=AsyncMock(return_value=(True, "Loaded 'fake-pkg'."))),
        ):
            auto_res = self.client.post(
                "/api/execute",
                json={"language": "python", "code": "import fake_pkg\nprint('AUTO_OK')", "auto_install": True},
            )
            self.assertEqual(auto_res.status_code, 200, auto_res.text)
            auto_body = auto_res.json()
            self.assertEqual(auto_body["status"], "success")
            self.assertEqual(auto_body["stdout"], "AUTO_OK\n")
            self.assertEqual(auto_body["auto_installed_packages"], ["fake-pkg"])

    def test_data_files_and_nltk_vader_lexicon_support(self) -> None:
        import base64
        from app import packages as pkg_mod

        # 1. NLTK vader_lexicon & vander_lexicon typo alias detection + catalog presence
        self.assertEqual(
            pkg_mod.detect_missing_library("python", "LookupError: Resource vader_lexicon not found.", ""),
            ("vader_lexicon", "nltk:vader_lexicon"),
        )
        self.assertEqual(
            pkg_mod.detect_missing_library("python", "LookupError: Resource vander_lexicon not found.", ""),
            ("vader_lexicon", "nltk:vader_lexicon"),
        )
        cat = self.client.get("/api/packages?language=python").json()
        by_pkg = {p["package"]: p for p in cat["packages"]}
        self.assertIn("nltk:vader_lexicon", by_pkg)
        if pkg_mod._installed_nltk_corpora():
            self.assertTrue(by_pkg["nltk:vader_lexicon"]["installed"])

        # 2. Live VADER SentimentIntensityAnalyzer run if nltk & vader_lexicon present locally
        if self._has_python_lib("nltk") and "vader_lexicon" in pkg_mod._installed_nltk_corpora():
            vader_res = self.client.post(
                "/api/execute",
                json={
                    "language": "python",
                    "code": (
                        "from nltk.sentiment.vader import SentimentIntensityAnalyzer\n"
                        "sia = SentimentIntensityAnalyzer()\n"
                        "score = sia.polarity_scores('Ray Compiler is amazing and fast!')\n"
                        "print('VADER_OK', score['compound'] > 0)\n"
                    ),
                },
            )
            self.assertEqual(vader_res.status_code, 200, vader_res.text)
            self.assertEqual(vader_res.json()["status"], "success", vader_res.json())
            self.assertIn("VADER_OK True", vader_res.json()["stdout"])

        # 3. Auxiliary workspace data_files (text, nested subdir, base64, traversal ignored)
        b64_payload = "data:text/plain;base64," + base64.b64encode(b"lexicon-token-ok").decode("ascii")
        py_files_res = self.client.post(
            "/api/execute",
            json={
                "language": "python",
                "code": (
                    "import json, os\n"
                    "rows = open('scores.csv').read().strip().splitlines()\n"
                    "cfg = json.load(open('data/config.json'))\n"
                    "bin_txt = open('vader.txt').read()\n"
                    "print('FILES_OK', len(rows), cfg['mode'], bin_txt, os.path.exists('../escaped.txt'))\n"
                ),
                "data_files": [
                    {"name": "scores.csv", "content": "name,score\nray,100\n"},
                    {"name": "data/config.json", "content": '{"mode": "corpus"}'},
                    {"name": "vader.txt", "content": b64_payload},
                    {"name": "../escaped.txt", "content": "nope"},
                ],
            },
        )
        self.assertEqual(py_files_res.status_code, 200, py_files_res.text)
        self.assertEqual(py_files_res.json()["status"], "success", py_files_res.json())
        self.assertIn("FILES_OK 2 corpus lexicon-token-ok False", py_files_res.json()["stdout"])

        # 4. Data files persist on saved projects
        saved = self.client.post(
            "/api/projects",
            json={
                "title": "Dataset Project",
                "language": "python",
                "code": "print(open('notes.txt').read())",
                "data_files": [{"name": "notes.txt", "content": "saved-corpus"}],
            },
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        proj = saved.json()["project"]
        self.assertEqual(proj["data_files"], [{"name": "notes.txt", "content": "saved-corpus"}])
        fetched = self.client.get(f"/api/projects/{proj['id']}").json()["project"]
        self.assertEqual(fetched["data_files"], [{"name": "notes.txt", "content": "saved-corpus"}])

        # 5. Missing dataset detection & Windows/macOS local path auto-mapping
        from app.packages import detect_missing_data_file

        self.assertEqual(
            detect_missing_data_file(
                "python",
                "FileNotFoundError: [Errno 2] No such file or directory: 'C:\\\\Users\\\\ray\\\\students.csv'",
            ),
            "C:\\Users\\ray\\students.csv",
        )
        self.assertEqual(
            detect_missing_data_file(
                "javascript",
                "Error: ENOENT: no such file or directory, open 'dataset/iris.json'",
            ),
            "dataset/iris.json",
        )
        self.assertEqual(
            detect_missing_data_file(
                "java",
                "java.io.FileNotFoundException: scores.txt (No such file or directory)",
            ),
            "scores.txt",
        )
        self.assertIsNone(
            detect_missing_data_file(
                "python",
                "FileNotFoundError: [Errno 2] No such file or directory: '/tmp/ray_exec_xyz/internal.py'",
            )
        )

        # POST /api/execute flags missing_data_file on FileNotFoundError
        missing_exec = self.client.post(
            "/api/execute",
            json={
                "language": "python",
                "code": "print(open('missing_scores.csv').read())",
            },
        )
        self.assertEqual(missing_exec.status_code, 200, missing_exec.text)
        missing_payload = missing_exec.json()
        self.assertEqual(missing_payload["status"], "runtime_error")
        self.assertEqual(missing_payload.get("missing_data_file"), "missing_scores.csv")

        # Uploading the dataset lets local Windows/macOS paths in Python resolve transparently
        win_mac_exec = self.client.post(
            "/api/execute",
            json={
                "language": "python",
                "code": (
                    "import os\n"
                    "win_path = r'C:\\Users\\chayan\\Downloads\\missing_scores.csv'\n"
                    "mac_path = '/Users/chayan/Desktop/missing_scores.csv'\n"
                    "assert os.path.exists(win_path) and os.path.isfile(mac_path)\n"
                    "print('WIN_OK=' + open(win_path).read().strip().replace('\\n', '|'))\n"
                    "print('MAC_OK=' + open(mac_path).read().strip().replace('\\n', '|'))\n"
                ),
                "data_files": [
                    {"name": "missing_scores.csv", "content": "name,score\nray,99"}
                ],
            },
        )
        self.assertEqual(win_mac_exec.status_code, 200, win_mac_exec.text)
        win_mac_json = win_mac_exec.json()
        self.assertEqual(win_mac_json["status"], "success", win_mac_json)
        self.assertIn("WIN_OK=name,score|ray,99", win_mac_json["stdout"])
        self.assertIn("MAC_OK=name,score|ray,99", win_mac_json["stdout"])

        # Uploaded image files (data:image/png;base64,...) decode to raw PNG bytes & remap local paths
        tiny_png_b64 = (
            "data:image/png;base64,"
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
        )
        img_exec = self.client.post(
            "/api/execute",
            json={
                "language": "python",
                "code": (
                    "with open(r'C:\\Users\\chayan\\Pictures\\sample.png', 'rb') as fp:\n"
                    "    hdr = fp.read(8)\n"
                    "assert hdr[:4] == b'\\x89PNG', hdr\n"
                    "print('IMG_BYTES_OK', len(hdr))\n"
                ),
                "data_files": [{"name": "sample.png", "content": tiny_png_b64}],
            },
        )
        self.assertEqual(img_exec.status_code, 200, img_exec.text)
        img_json = img_exec.json()
        self.assertEqual(img_json["status"], "success", img_json)
        self.assertIn("IMG_BYTES_OK 8", img_json["stdout"])

    def test_database_snapshot_sync_and_restore_across_container_reset(self) -> None:
        from app import db_sync

        stored_rows: dict[str, bytes] = {}

        class FakeCursor:
            def __init__(self) -> None:
                self._result = None

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql: str, params=None):
                norm = " ".join(sql.split()).lower()
                if "insert into ray_compiler_snapshots" in norm and params:
                    stored_rows[params[0]] = bytes(params[1])
                elif "select payload from ray_compiler_snapshots" in norm and params:
                    val = stored_rows.get(params[0])
                    self._result = (val,) if val is not None else None

            def fetchone(self):
                return self._result

        class FakePgConn:
            def cursor(self):
                return FakeCursor()

            def commit(self):
                return None

            def close(self):
                return None

        # 1) Create profile, session, project, and chat message in SQLite
        prof, _ = database.create_profile(
            name="Persistent User",
            username="persistuser",
            passkey="secret123",
            email="persist@example.com",
            db_path=self.test_db,
        )
        tok = database.create_session(prof["id"], db_path=self.test_db)
        proj = database.create_project(
            title="Saved Forever App",
            language="python",
            code="print('NEVER_LOST')",
            owner_id=prof["id"],
            db_path=self.test_db,
        )

        fake_url = "postgresql://raycompiler:pass@db.internal:5432/raycompiler"
        with patch.object(db_sync, "_pg_connect", side_effect=lambda _u: FakePgConn()):
            synced = db_sync.sync_database_snapshot(self.test_db, database_url=fake_url)
            self.assertTrue(synced)
            self.assertIn("primary", stored_rows)

            # 2) Simulate ephemeral container wipe (delete local .db file completely)
            self.test_db.unlink()
            self.assertFalse(self.test_db.exists())

            # 3) Restore on cold startup and confirm every record is intact
            restored = db_sync.restore_database_if_needed(
                self.test_db, database_url=fake_url, force=True
            )
            self.assertTrue(restored)
            self.assertTrue(self.test_db.exists())

        database.init_db(self.test_db)
        restored_prof = database.get_profile_by_session(tok, db_path=self.test_db)
        self.assertIsNotNone(restored_prof)
        self.assertEqual(restored_prof["username"], "persistuser")
        restored_projects = database.list_projects(owner_id=prof["id"], db_path=self.test_db)
        self.assertEqual(len(restored_projects), 1)
        self.assertEqual(restored_projects[0]["id"], proj["id"])
        self.assertEqual(restored_projects[0]["code"], "print('NEVER_LOST')")

    def test_backblaze_b2_snapshot_sync_and_github_pages_redirect(self) -> None:
        import hashlib
        from app import db_sync
        from app.config import settings

        b2_objects: dict[str, tuple[bytes, str]] = {}

        class FakeB2Response:
            def __init__(self, status_code: int, json_data=None, content: bytes = b"") -> None:
                self.status_code = status_code
                self._json_data = json_data
                self.content = content

            def json(self):
                return self._json_data

            def raise_for_status(self) -> None:
                if self.status_code >= 400:
                    raise RuntimeError(f"HTTP {self.status_code}")

        db_sync._b2_auth_cache.clear()
        db_sync._b2_upload_url_cache.clear()
        db_sync._last_b2_sha1_cache.clear()
        b2_counts = {"auth": 0, "upload": 0}

        class FakeB2Client:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def get(self, url: str, **_kwargs):
                if url.endswith("/b2_authorize_account"):
                    b2_counts["auth"] += 1
                    return FakeB2Response(
                        200,
                        {
                            "accountId": "acc-1",
                            "authorizationToken": "auth-tok",
                            "apiInfo": {
                                "storageApi": {
                                    "apiUrl": "https://api.b2.example",
                                    "downloadUrl": "https://dl.b2.example",
                                    "allowed": {
                                        "bucketId": "bucket-123",
                                        "bucketName": "raycompiler-data",
                                    },
                                }
                            },
                        },
                    )
                if url.endswith("/b2_get_upload_url"):
                    return FakeB2Response(
                        200,
                        {
                            "uploadUrl": "https://upload.b2.example/upload/1",
                            "authorizationToken": "up-tok",
                        },
                    )
                if "/file/raycompiler-data/" in url:
                    obj_name = url.split("/file/raycompiler-data/", 1)[1]
                    entry = b2_objects.get(obj_name)
                    if entry is None:
                        return FakeB2Response(404)
                    return FakeB2Response(200, content=entry[0])
                return FakeB2Response(404)

            def post(self, url: str, headers=None, content: bytes = b"", **_kwargs):
                if url == "https://upload.b2.example/upload/1":
                    b2_counts["upload"] += 1
                    assert headers is not None
                    expected_sha1 = hashlib.sha1(content).hexdigest()
                    assert headers["X-Bz-Content-Sha1"] == expected_sha1
                    obj_name = headers["X-Bz-File-Name"]
                    b2_objects[obj_name] = (bytes(content), expected_sha1)
                    return FakeB2Response(200, {"fileName": obj_name})
                return FakeB2Response(404)

        prof, _ = database.create_profile(
            name="B2 User",
            username="b2user",
            passkey="b2pass123",
            email="b2@example.com",
            db_path=self.test_db,
        )
        proj = database.create_project(
            title="B2 Saved Project",
            language="python",
            code="print('B2_OK')",
            owner_id=prof["id"],
            db_path=self.test_db,
        )

        with patch.object(db_sync, "_b2_http_client", side_effect=lambda: FakeB2Client()):
            ok = db_sync.sync_database_snapshot(
                self.test_db,
                database_url="",
                b2_key_id="key-1",
                b2_application_key="secret-1",
                b2_bucket_name="raycompiler-data",
                b2_object_name="ray_compiler_snapshot.db.zlib",
            )
            self.assertTrue(ok)
            self.assertIn("ray_compiler_snapshot.db.zlib", b2_objects)

            # Repeated sync without DB changes is deduplicated (0 extra auth or upload calls)
            ok_dup = db_sync.sync_database_snapshot(
                self.test_db,
                database_url="",
                b2_key_id="key-1",
                b2_application_key="secret-1",
                b2_bucket_name="raycompiler-data",
                b2_object_name="ray_compiler_snapshot.db.zlib",
            )
            self.assertTrue(ok_dup)
            self.assertEqual(b2_counts["auth"], 1)
            self.assertEqual(b2_counts["upload"], 1)

            # Wipe local SQLite file completely and restore from Backblaze B2
            self.test_db.unlink()
            restored = db_sync.restore_database_if_needed(
                self.test_db,
                database_url="",
                force=True,
                b2_key_id="key-1",
                b2_application_key="secret-1",
                b2_bucket_name="raycompiler-data",
                b2_object_name="ray_compiler_snapshot.db.zlib",
            )
            self.assertTrue(restored)

        database.init_db(self.test_db)
        restored_projects = database.list_projects(owner_id=prof["id"], db_path=self.test_db)
        self.assertEqual(len(restored_projects), 1)
        self.assertEqual(restored_projects[0]["id"], proj["id"])
        self.assertEqual(restored_projects[0]["code"], "print('B2_OK')")

        # PUBLIC_FRONTEND_URL redirects browser root traffic to GitHub Pages while /api/health stays 200
        from dataclasses import replace as dc_replace

        with patch(
            "app.main.settings",
            dc_replace(
                settings,
                public_frontend_url="https://thechayanray.github.io/raycompiler/",
            ),
        ):
            redir = self.client.get("/", follow_redirects=False)
            self.assertEqual(redir.status_code, 307)
            self.assertEqual(
                redir.headers.get("location"),
                "https://thechayanray.github.io/raycompiler/",
            )
            api_ok = self.client.get("/api/health")
            self.assertEqual(api_ok.status_code, 200)

    def test_b2_primary_failover_to_neon_on_cap_and_reconcile(self) -> None:
        import httpx
        from app import db_sync

        db_sync._b2_auth_cache.clear()
        db_sync._b2_upload_url_cache.clear()
        db_sync._last_b2_sha1_cache.clear()
        db_sync._last_b2_sync_monotonic.clear()
        db_sync._b2_cooldown_until = 0.0
        db_sync._pg_fallback_active = False

        pg_rows: dict[str, bytes] = {}
        b2_objects: dict[str, bytes] = {}
        b2_capped = {"flag": False}

        class FakePgCursor:
            def __init__(self) -> None:
                self._res = None

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql: str, params=None):
                norm = " ".join(sql.split()).lower()
                if "insert into ray_compiler_snapshots" in norm and params:
                    pg_rows[params[0]] = bytes(params[1])
                elif "select payload from ray_compiler_snapshots" in norm and params:
                    val = pg_rows.get(params[0])
                    self._res = (val,) if val is not None else None
                elif "delete from ray_compiler_snapshots" in norm and params:
                    pg_rows.pop(params[0], None)

            def fetchone(self):
                return self._res

        class FakePgConn:
            def cursor(self):
                return FakePgCursor()

            def commit(self):
                return None

            def close(self):
                return None

        class FakeB2Resp:
            def __init__(self, status_code: int, json_data=None, content: bytes = b"") -> None:
                self.status_code = status_code
                self._json_data = json_data
                self.content = content

            def json(self):
                return self._json_data

            def raise_for_status(self) -> None:
                if self.status_code >= 400:
                    req = httpx.Request("POST", "https://api.b2.example/test")
                    resp = httpx.Response(self.status_code, request=req)
                    raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=req, response=resp)

        class FakeB2Client:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def get(self, url: str, **_kwargs):
                if b2_capped["flag"]:
                    return FakeB2Resp(403)
                if url.endswith("/b2_authorize_account"):
                    return FakeB2Resp(
                        200,
                        {
                            "accountId": "acc-1",
                            "authorizationToken": "tok-1",
                            "apiInfo": {
                                "storageApi": {
                                    "apiUrl": "https://api.b2.example",
                                    "downloadUrl": "https://dl.b2.example",
                                    "allowed": {"bucketId": "b-1"},
                                }
                            },
                        },
                    )
                if url.endswith("/b2_get_upload_url"):
                    return FakeB2Resp(
                        200,
                        {"uploadUrl": "https://up.b2.example/u1", "authorizationToken": "utok"},
                    )
                if "/file/b2bucket/" in url:
                    obj = url.split("/file/b2bucket/", 1)[1]
                    if obj not in b2_objects:
                        return FakeB2Resp(404)
                    return FakeB2Resp(200, content=b2_objects[obj])
                return FakeB2Resp(404)

            def post(self, url: str, headers=None, content: bytes = b"", **_kwargs):
                if b2_capped["flag"]:
                    return FakeB2Resp(403)
                if url == "https://up.b2.example/u1":
                    assert headers is not None
                    b2_objects[headers["X-Bz-File-Name"]] = bytes(content)
                    return FakeB2Resp(200, {"ok": True})
                return FakeB2Resp(404)

        prof, _ = database.create_profile(
            name="Primary B2 User",
            username="b2primary",
            passkey="pass1234",
            email="b2p@example.com",
            db_path=self.test_db,
        )
        fake_pg = "postgresql://neon:pass@ep.neon.tech/neondb"
        with patch.object(db_sync, "_pg_connect", side_effect=lambda _u: FakePgConn()), patch.object(
            db_sync, "_b2_http_client", side_effect=lambda: FakeB2Client()
        ):
            # 1) Normal state: writes ONLY to Backblaze B2, keeping Neon empty
            ok1 = db_sync.sync_database_snapshot(
                self.test_db,
                database_url=fake_pg,
                b2_key_id="k1",
                b2_application_key="s1",
                b2_bucket_name="b2bucket",
                b2_object_name="snap.zlib",
            )
            self.assertTrue(ok1)
            self.assertIn("snap.zlib", b2_objects)
            self.assertEqual(pg_rows, {})

            # 2) Backblaze hits 403 daily cap -> automatically fails over to Neon!
            b2_capped["flag"] = True
            database.create_project(
                title="Saved During B2 Cap",
                language="python",
                code="print('SAFE_IN_NEON')",
                owner_id=prof["id"],
                db_path=self.test_db,
            )
            ok2 = db_sync.sync_database_snapshot(
                self.test_db,
                database_url=fake_pg,
                b2_key_id="k1",
                b2_application_key="s1",
                b2_bucket_name="b2bucket",
                b2_object_name="snap.zlib",
            )
            self.assertTrue(ok2)
            self.assertIn("primary", pg_rows)
            self.assertGreater(db_sync._b2_cooldown_until, 0.0)

            # 3) Cold boot after Backblaze reset reconciles latest snapshot from Neon back to B2 & clears Neon!
            self.test_db.unlink()
            b2_capped["flag"] = False
            db_sync._b2_cooldown_until = 0.0
            restored = db_sync.restore_database_if_needed(
                self.test_db,
                database_url=fake_pg,
                force=True,
                b2_key_id="k1",
                b2_application_key="s1",
                b2_bucket_name="b2bucket",
                b2_object_name="snap.zlib",
            )
            self.assertTrue(restored)
            self.assertEqual(pg_rows, {})

        database.init_db(self.test_db)
        restored_projects = database.list_projects(owner_id=prof["id"], db_path=self.test_db)
        self.assertEqual(len(restored_projects), 1)
        self.assertEqual(restored_projects[0]["code"], "print('SAFE_IN_NEON')")


if __name__ == "__main__":
    unittest.main()
