"""Todoist: the spoken parser, the API client and the tool, against a local fake of API v1 (no network)."""

from __future__ import annotations

import json
import sys
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_linux.engine import todoist  # noqa: E402
from ai_linux.engine import tools as T  # noqa: E402

TOKEN = "dummy-token"
TASKS = [{"id": "1", "content": "Buy milk", "due": {"string": "today"}},
         {"id": "2", "content": "Call mom", "due": {"string": "today"}},
         {"id": "3", "content": "Renew passport", "due": {"string": "Oct 28"}}]


class FakeTodoist:
    """Just enough of https://api.todoist.com/api/v1 for the tool, with dummy tasks."""

    def __init__(self):
        self.calls: list[tuple[str, str, dict]] = []
        self.tasks = [dict(t) for t in TASKS]
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def _send(self, code, body=None):
                raw = json.dumps(body).encode() if body is not None else b""
                self.send_response(code)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _auth(self):
                if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                    self._send(401, {"error": "Unauthorized"})
                    return False
                return True

            def do_GET(self):
                url = urllib.parse.urlsplit(self.path)
                q = dict(urllib.parse.parse_qsl(url.query))
                fake.calls.append(("GET", url.path, q))
                if not self._auth():
                    return
                if url.path != "/api/v1/tasks/filter":
                    return self._send(404, {"error": "not found"})
                query = q.get("query", "")
                if query.startswith("search: "):
                    words = query[8:].lower().split()
                    hits = [t for t in fake.tasks if all(w in t["content"].lower() for w in words)]
                elif query == "overdue":
                    hits = [t for t in fake.tasks if t["due"]["string"] != "today"]
                elif query == "tomorrow":
                    hits = []
                else:
                    hits = list(fake.tasks)
                self._send(200, {"results": hits, "next_cursor": None})

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}")
                fake.calls.append(("POST", self.path, body))
                if not self._auth():
                    return
                if self.path == "/api/v1/tasks/quick":
                    text = body["text"]
                    due = "tomorrow at 17:00" if "tomorrow at 5" in text else None
                    content = text.replace(" tomorrow at 5", "")
                    task = {"id": "9", "content": content, "due": {"string": due} if due else None}
                    fake.tasks.append(task)
                    return self._send(200, task)
                if self.path.startswith("/api/v1/tasks/") and self.path.endswith("/close"):
                    tid = self.path.split("/")[-2]
                    fake.tasks = [t for t in fake.tasks if t["id"] != tid]
                    return self._send(204)
                self._send(404, {"error": "not found"})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}/api/v1"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class ParseTests(unittest.TestCase):
    def p(self, text):
        return T._p_todoist(text, T.Env(None))

    def test_add(self):
        self.assertEqual(self.p("Add buy milk tomorrow at 5 to Todoist."),
                         {"action": "add", "text": "buy milk tomorrow at 5"})
        self.assertEqual(self.p("add call mom to my to-do list for friday"),
                         {"action": "add", "text": "call mom for friday"})
        self.assertEqual(self.p("put renew passport on my todoist"), {"action": "add", "text": "renew passport"})
        self.assertEqual(self.p("add a task to call the bank"), {"action": "add", "text": "call the bank"})
        self.assertEqual(self.p("create a new Todoist task pay rent on the 1st"),
                         {"action": "add", "text": "pay rent on the 1st"})

    def test_add_as_people_say_it(self):  # real requests, 2026-10-31: "Todoist" heard as "tourists"
        self.assertEqual(self.p("Create a new task in tourists to call my friend."),
                         {"action": "add", "text": "call my friend"})
        self.assertEqual(self.p("Create a new task in to do list to call all my friends."),
                         {"action": "add", "text": "call all my friends"})
        self.assertEqual(self.p("Create a task, uh to call my friend."), {"action": "add", "text": "call my friend"})

    def test_regarding_and_about_are_not_the_task(self):
        # "Added regarding uploading the GitHub projects, due 18 Nov." (2026-11-18): Todoist took "today" out
        for text, want in (("Add a task to today regarding uploading the GitHub projects.",
                            "uploading the GitHub projects today"),
                           ("Add a task regarding the electricity bill.", "the electricity bill"),
                           ("Add a task concerning the visa forms for Friday", "the visa forms for Friday"),
                           ("Add a task related to the GitHub cleanup", "the GitHub cleanup"),
                           ("Add a task to Todoist regarding the demo video", "the demo video"),
                           ("Add a task for tomorrow to call the bank", "call the bank tomorrow"),
                           ("Add a task to call mom about the trip", "call mom about the trip")):
            self.assertEqual(self.p(text), {"action": "add", "text": want}, text)

    def test_a_task_without_its_words_is_asked_for(self):
        for text in ("Can you create a new task for me?", "Create a task?",
                     "Can you do one thing, can you create a new task?",
                     "Yeah, I am feeling better, you can create a new task."):
            self.assertEqual(self.p(text), {"action": "add", "text": ""}, text)  # never "me" or the chat before it

    def test_the_request_words_are_never_the_task(self):  # review 2026-11-03: the request itself became the task
        for text, want in (("Create a new task in Todoist to buy milk tomorrow", "buy milk tomorrow"),
                           ("Add a task to Todoist to call mom", "call mom"),
                           ("Add a task to my Todoist: buy eggs", "buy eggs"),
                           ("Add to my Todoist buy milk", "buy milk"),
                           ("In Todoist, create a task to call mom", "call mom"),
                           ("Create a new task called groceries in Todoist", "groceries"),
                           ("Create a task to buy milk in my Todoist", "buy milk"),
                           ("Could you please add a new task in Todoist to renew my passport next Monday?",
                            "renew my passport next Monday"),
                           ("Add renew passport next Monday to my Todoist.", "renew passport next Monday"),
                           ("Can you create a new task for me to call mom?", "call mom"),
                           ("Create a task that I need to call mom", "call mom"),
                           ("Hey, what's up? Create a task to call mom", "call mom"),
                           ("Make sure you add a task to call mom", "call mom")):
            self.assertEqual(self.p(text), {"action": "add", "text": want}, text)

    def test_only_the_list_name_or_politeness_means_no_words_yet(self):
        for text in ("Create a new task in Todoist.", "Can you create a new task in tourists?",
                     "Create a task in to do list.", "Create a task on my to do list.", "Add a task to my Todoist.",
                     "Can you create a task for me, please?", "Please create a task for me now",
                     "Create a task for us please", "Add a new task right now", "Add it to my Todoist",
                     "Add that to Todoist"):
            self.assertEqual(self.p(text), {"action": "add", "text": ""}, text)

    def test_saying_not_to_or_asking_how_adds_nothing(self):
        for text in ("Don't create a task.", "I don't want to create a task", "So how do I create a task?",
                     "Can you tell me how to create a task?", "Please do not add a task to Todoist",
                     "Can I create a task from here?"):
            self.assertIsNone(self.p(text), text)

    def test_polite_ways_of_asking_still_add(self):
        for text in ("Why don't you add a task to call mom", "Why not add a task to call mom",
                     "I was wondering whether you could add a task to call mom", "Could you add a task to call mom"):
            self.assertEqual(self.p(text), {"action": "add", "text": "call mom"}, text)

    def test_a_misheard_list_name_at_the_end_is_cut_only_when_it_is_the_list(self):
        self.assertEqual(self.p("Add buy milk to tourists"), {"action": "add", "text": "buy milk"})
        self.assertEqual(self.p("Add a task to give a talk to tourists"),
                         {"action": "add", "text": "give a talk to tourists"})
        self.assertEqual(self.p("Create a task to call mom in tourists."), {"action": "add", "text": "call mom"})

    def test_fillers_go_but_words_that_look_like_them_stay(self):
        self.assertEqual(self.p("Create a task, um, to email UM admissions"),
                         {"action": "add", "text": "email UM admissions"})
        self.assertEqual(self.p("Create a task um uh-huh call mom"), {"action": "add", "text": "call mom"})
        self.assertEqual(self.p("Um, create a task to call mom"), {"action": "add", "text": "call mom"})

    def test_how_many_tasks(self):
        self.assertEqual(self.p("how many tasks are there in my to do list?"), {"action": "list", "when": "today"})
        self.assertEqual(self.p("How many tasks can to do is right now?"), {"action": "list", "when": "today"})

    def test_list(self):
        self.assertEqual(self.p("what's on my Todoist today?"), {"action": "list", "when": "today"})
        self.assertEqual(self.p("what tasks do I have tomorrow"), {"action": "list", "when": "tomorrow"})
        self.assertEqual(self.p("any overdue tasks?"), {"action": "list", "when": "overdue"})
        self.assertEqual(self.p("read my to-do list"), {"action": "list", "when": "today"})
        self.assertEqual(self.p("show my tasks for this week"), {"action": "list", "when": "week"})

    def test_complete(self):
        self.assertEqual(self.p("mark buy milk as done"), {"action": "complete", "task": "buy milk"})
        self.assertEqual(self.p("mark buy milk done in Todoist"), {"action": "complete", "task": "buy milk"})
        self.assertEqual(self.p("tick off call mom"), {"action": "complete", "task": "call mom"})
        self.assertEqual(self.p("complete the task pay rent"), {"action": "complete", "task": "pay rent"})

    def test_not_todoist(self):
        for text in ("remind me to buy milk at 5", "add a timer for 5 minutes", "what's the weather today",
                     "mark this email as read", "complete the sentence for me", "open my files", "",
                     "how do I create a task?", "why can't I make a task"):
            self.assertIsNone(self.p(text), text)


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeTodoist()
        self.addCleanup(self.fake.close)
        patcher = mock.patch.object(todoist, "API", self.fake.base)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.asked = []
        self.answer = True
        self.env = T.Env(None, confirm=lambda req: (self.asked.append(req), self.answer)[1],
                         secret={"todoist": TOKEN}.get)

    def test_add_says_the_parsed_due_date(self):
        r = T.run_todoist({"action": "add", "text": "buy milk tomorrow at 5"}, self.env)
        self.assertTrue(r.ok)
        self.assertEqual(r.say, "Added buy milk, due tomorrow at 17:00.")
        self.assertEqual(self.fake.calls[-1][1:], ("/api/v1/tasks/quick", {"text": "buy milk tomorrow at 5"}))

    def test_add_with_no_words_asks_what_the_task_is(self):
        r = T.run_todoist({"action": "add", "text": ""}, self.env)
        self.assertTrue(r.ok)
        self.assertEqual(r.say, "What should the task say?")
        self.assertEqual(r.followup("call my friend tomorrow"), {"action": "add", "text": "call my friend tomorrow"})
        for other in ("what's the weather like?", ""):
            self.assertIsNone(r.followup(other), other)  # a new question is not the task
        self.assertFalse(any(c[1].endswith("/quick") for c in self.fake.calls))

    def test_no_to_the_question_closes_it(self):  # review 2026-11-03: "Nah" and "Not now" became tasks
        r = T.run_todoist({"action": "add", "text": ""}, self.env)
        for no in ("never mind", "No.", "cancel", "Nah", "Not now", "Don't bother", "No thanks", "Nope, forget it",
                   "nah, leave it", "Nothing."):
            self.assertEqual(r.followup(no), "Okay, no task.", no)

    def test_a_yes_or_thanks_is_not_the_task(self):
        r = T.run_todoist({"action": "add", "text": ""}, self.env)
        for other in ("Yes", "Okay.", "Sure", "Thanks", "Thank you!", "Yeah, okay", "it", "Hmm",
                      "Yes please", "Okay go ahead", "Sure, do it", "Of course", "please", "Hmm, let me think",
                      "Let me see", "One second"):
            self.assertIsNone(r.followup(other), other)
        self.assertEqual(r.followup("Yes, call mom"), {"action": "add", "text": "call mom"})

    def test_a_task_that_starts_like_a_no_is_still_the_task(self):
        r = T.run_todoist({"action": "add", "text": ""}, self.env)
        for task in ("Cancel my Netflix subscription", "Stop by the pharmacy", "Nothing but net practice"):
            self.assertEqual(r.followup(task), {"action": "add", "text": task}, task)
        self.assertEqual(r.followup("No, call mom instead"), {"action": "add", "text": "call mom instead"})
        self.assertEqual(r.followup("Okay, um, buy milk."), {"action": "add", "text": "buy milk"})

    def test_list_reads_a_short_list(self):
        r = T.run_todoist({"action": "list", "when": "today"}, self.env)
        self.assertEqual(r.say, "You have 3 tasks for today: Buy milk, Call mom and Renew passport.")
        self.assertEqual(self.fake.calls[-1][2]["query"], "today | overdue")
        self.assertEqual(T.run_todoist({"action": "list", "when": "tomorrow"}, self.env).say,
                         "Nothing in Todoist for tomorrow.")
        r = T.run_todoist({"action": "list", "when": "overdue"}, self.env)
        self.assertEqual(r.say, "You have 1 overdue task: Renew passport.")

    def test_long_list_is_cut_for_speaking(self):
        self.fake.tasks = [{"id": str(i), "content": f"Task {i}", "due": None} for i in range(9)]
        r = T.run_todoist({"action": "list"}, self.env)
        self.assertEqual(r.say, "You have 9 tasks for today: Task 0, Task 1, Task 2, Task 3, Task 4 and 4 more.")

    def test_complete_asks_then_closes_the_matching_task(self):
        r = T.run_todoist({"action": "complete", "task": "the milk"}, self.env)
        self.assertTrue(r.ok)
        self.assertEqual(r.say, "Marked Buy milk as done.")
        self.assertEqual(self.asked[0].detail, "Mark Buy milk as done?")
        self.assertEqual(self.fake.calls[-1][:2], ("POST", "/api/v1/tasks/1/close"))

    def test_complete_declined_or_unknown_closes_nothing(self):
        self.answer = False
        self.assertFalse(T.run_todoist({"action": "complete", "task": "call mom"}, self.env).ok)
        r = T.run_todoist({"action": "complete", "task": "water the plants"}, self.env)
        self.assertEqual(r.say, "I couldn't find a Todoist task like water the plants.")
        self.assertFalse(any(c[1].endswith("/close") for c in self.fake.calls))

    def test_without_or_with_a_wrong_token(self):
        r = T.run_todoist({"action": "list"}, T.Env(None))
        self.assertIn("isn't connected", r.say)
        r = T.run_todoist({"action": "list"}, T.Env(None, secret={"todoist": "wrong"}.get))
        self.assertEqual(r.say, "Todoist didn't accept your token. You can change it in Tools, under Todoist.")

    def test_unreachable(self):
        with mock.patch.object(todoist, "API", "http://127.0.0.1:9/api/v1"):
            r = T.run_todoist({"action": "list"}, self.env)
        self.assertEqual(r.say, "I couldn't reach Todoist.")

    def test_model_filled_arguments_in_odd_shapes(self):
        for args in ({}, {"action": "add"}, {"action": "add", "text": ""}, {"action": "nope"},
                     {"action": "complete"}, {"action": "list", "when": "someday"}, {"action": ["add"]}):
            T.run_todoist(args, self.env)  # never raises; asks or reads the default list


class MenuTests(unittest.TestCase):
    def test_todoist_on_the_menu_only_with_a_token(self):
        from ai_linux.engine.brain import Brain
        settings = {"web_access": False}.get
        without = Brain(settings, T.Env(None), speak=lambda s: None)
        with_token = Brain(settings, T.Env(None, secret={"todoist": TOKEN}.get), speak=lambda s: None)
        self.assertNotIn("todoist", [t.name for t in without.tools()])
        self.assertIn("todoist", [t.name for t in with_token.tools()])


class UnsureRouterTests(unittest.TestCase):
    def test_finishing_a_task_asks_once_when_the_router_was_unsure(self):
        import threading
        from ai_linux.engine import brain as B
        fake = FakeTodoist()
        self.addCleanup(fake.close)
        asked = []
        env = T.Env(None, confirm=lambda r: (asked.append(r.detail), True)[1], secret={"todoist": TOKEN}.get)
        env.executor = mock.Mock(gate=mock.Mock(check=mock.Mock(return_value=mock.Mock(allowed=True))))
        settings = {"escalate_threshold": 0.85, "action_feedback": "speech", "wake_word": "phoenix"}.get
        b = B.Brain(settings, env, speak=lambda s: None)
        with mock.patch.object(todoist, "API", fake.base), \
                mock.patch.object(b, "route", return_value=("todoist", 0.6, "jiwo", {"todoist": 0.6})):
            turn = b.handle("mark call mom as done", cancel=threading.Event())
        self.assertEqual(asked, ["Mark Call mom as done?"])
        self.assertEqual((turn["reply"], turn["route"]), ("Marked Call mom as done.", "rule"))  # a plain order: the rules take it

    def run_with_actions(self, armed, args):
        import threading
        from types import SimpleNamespace
        from ai_linux.engine import brain as B
        from ai_linux.safety import ActionGate
        fake = FakeTodoist()
        self.addCleanup(fake.close)
        env = T.Env(SimpleNamespace(gate=ActionGate(armed=armed, confirm_globs=[])), confirm=lambda r: True,
                    secret={"todoist": TOKEN}.get)
        b = B.Brain({"escalate_threshold": 0.85, "wake_word": "phoenix"}.get, env, speak=lambda s: None)
        turn = {"tools": [], "heard": "x", "latency": {}}
        with mock.patch.object(todoist, "API", fake.base):
            res = b._run_tools([("todoist", args)], turn, threading.Event(), speak=False)[0]
        return res, turn["tools"][0]["verdict"], [c for c in fake.calls if c[0] == "POST"]

    def test_actions_off_stop_changes_but_not_reading(self):
        for args in ({"action": "add", "text": "buy milk"}, {"action": "complete", "task": "call mom"}):
            res, verdict, posted = self.run_with_actions(False, args)
            self.assertEqual((res.ok, verdict, posted), (False, "denied", []), args)
        res, verdict, _ = self.run_with_actions(False, {"action": "list"})
        self.assertEqual((res.ok, verdict), (True, "ran"))

    def test_actions_on_allow_changes(self):
        res, verdict, posted = self.run_with_actions(True, {"action": "add", "text": "buy milk"})
        self.assertEqual((res.ok, verdict, len(posted)), (True, "ran", 1))

if __name__ == "__main__":
    unittest.main()
