"""Plain commands by rule, and the guards on what the chat model says: every phrase here is one the user said in
the live test of 2026-11-08 (history.db), with what happened then in the comment."""

from __future__ import annotations

import importlib.util
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

if importlib.util.find_spec("numpy") is None:
    raise unittest.SkipTest("needs numpy (the engine's requirements)")

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from test_engine import FakeExecutor  # noqa: E402

from ai_linux.engine import apps as appdb  # noqa: E402
from ai_linux.engine import brain as brain_mod  # noqa: E402
from ai_linux.engine import claims, intents  # noqa: E402
from ai_linux.engine import tools as T  # noqa: E402
from ai_linux.schema import DEFAULTS  # noqa: E402

APPS = [
    appdb.App("org.gnome.Nautilus", "Files", ("folder",), "Access and organize files", "nautilus"),
    appdb.App("org.gnome.TextEditor", "Text Editor", ("write", "notepad"), "View and edit text files",
              "gnome-text-editor", ("Utility", "TextEditor")),
    appdb.App("resolve-fix", "DaVinci Resolve (fixed)", (), "Revolutionary new tools for editing", "resolve-fix"),
    appdb.App("google-chrome", "Google Chrome", ("web", "browser"), "Access the Internet", "chrome", ("Network",)),
    appdb.App("org.gnome.Ptyxis", "Ptyxis", ("terminal",), "", "ptyxis"),
]
NAMES = frozenset(t.name for t in T.TOOLS)


def env(**kw) -> T.Env:
    return T.Env(FakeExecutor(), apps=lambda: APPS, setting={"voice": "supertonic:F1", "web_access": True}.get,
                 on_bus=lambda app_id: True, **kw)


def hit(text: str, last_app: str = "", prev: str = ""):
    return intents.match(text, env(), NAMES, last_app, prev)


class RuleTests(unittest.TestCase):
    def test_what_the_user_said_runs_by_rule(self):
        cases = {
            "Open text editor.": ("open_app_or_link", {"target": "org.gnome.TextEditor"}),  # 0.49: "Opening" (false)
            "Open my picture folder.": ("open_file_manager", {"folder": "pictures"}),  # 0.59: asked, yes lost
            "Open my download folder.": ("open_file_manager", {"folder": "downloads"}),
            "switch to files.": ("switch_to_app", {"app": "org.gnome.Nautilus"}),  # opened a second window
            "Close the files.": ("close_app", {"app": "org.gnome.Nautilus"}),  # 0.55
            "Turn the volume up.": ("set_volume", {"action": "up"}),
            "Turn on volume to maximum.": ("set_volume", {"percent": 100}),
            "Run the command ls.": ("run_command", {"command": "ls"}),  # "I don't know how to run commands"
            "Run the command L s.": ("run_command", {"command": "ls"}),
            "Which app can edit video?": ("installed_apps", {"for": "edit video"}),  # named apps from the internet
            "Do you have any video editing app?": ("installed_apps", {"for": "video editing"}),  # 0.74: asked
            "What is the time right now?": ("get_time", {}),
            "What's my battery level?": ("system_status", {"aspect": "battery"}),
            "Set a timer for five minutes.": ("set_timer", {"action": "set", "message": "", "seconds": 300}),
            "Create a task for me.": ("todoist", {"text": "", "action": "add"}),  # 0.72, then 0.4: the big model
            "Play?": ("control_media", {"action": "play"}),  # 0.82
            "Change your voice.": ("set_voice", {"voice": "supertonic:F2"}),
            "Can you please lock the screen?": ("lock_screen", {}),
            "Can you open YouTube and on YouTube play the hello music":  # 0.63: asked, then "Okay, I won't"
                ("search_web", {"query": "hello music", "site": "youtube", "play": True}),
            "Can you please run the terminal?": ("open_terminal", {}),  # 13 Nov: the router asked "did you mean"
            "closed text editor.": ("close_app", {"app": "org.gnome.TextEditor"}),  # 13 Nov: "Closed the..." (false)
            "opened text editor": ("open_app_or_link", {"target": "org.gnome.TextEditor"}),
            "Can you run Chrome?": ("open_app_or_link", {"target": "google-chrome"}),
            "wrote a reply saying that thank you I will look into it":  # 0.84: asked, yes lost
                ("write_text", {"request": "Write a reply saying that thank you I will look into it"}),
        }
        for said, want in cases.items():
            self.assertEqual(hit(said), want, said)

    def test_every_way_of_asking_for_a_web_search_is_the_same_search(self):
        # "Open the web and search for..." reached the big model: "Did you mean Google?" (2026-11-18)
        want = ("search_web", {"query": "GNOME 50 release notes", "site": "web"})
        for text in ("Search the web for GNOME 50 release notes.", "Open the browser and search for GNOME 50 release notes.",
                     "Open the web and search for GNOME 50 release notes.", "Search on the browser for GNOME 50 release notes.",
                     "Search GNOME 50 release notes in the browser.", "Open Chrome and search for GNOME 50 release notes.",
                     "Can you open the browser and then search for GNOME 50 release notes?",
                     "Search online for GNOME 50 release notes.", "Search the internet for GNOME 50 release notes.",
                     "Go to the browser and search GNOME 50 release notes.", "Search for GNOME 50 release notes online.",
                     "Search for GNOME 50 release notes on the web."):
            self.assertEqual(hit(text), want, text)
        self.assertEqual(hit("search for online courses"), ("search_web", {"query": "online courses", "site": "web"}))
        self.assertEqual(hit("Open the browser and search YouTube for lofi"),
                         ("search_web", {"query": "lofi", "site": "youtube"}))
        self.assertEqual(hit("Search for best laptops on Google."), ("search_web", {"query": "best laptops", "site": "google"}))

    def test_a_search_with_nothing_to_search_asks_what(self):
        for text in ("Search the web.", "Search the web, yeah.", "Open the browser and search.", "Search online."):
            self.assertEqual(hit(text), ("search_web", {"query": "", "site": "web"}), text)
        e = env()
        res = T.run_search({"query": "", "site": "web"}, e)
        self.assertEqual(res.say, "What should I search for?")
        self.assertTrue(res.speak)  # spoken: the ok chime alone hid the question (2026-11-28)
        self.assertEqual(res.followup("GNOME 50 release notes."), {"query": "GNOME 50 release notes", "site": "web"})
        self.assertIsNone(res.followup("what?"))
        self.assertEqual(res.followup("never mind"), "Okay, no search.")

    def test_what_is_not_a_plain_command_goes_to_the_router(self):
        for said in ("don't open the text editor", "how do I open the text editor",
                     "Tell me a story about a phoenix that can learn to code.", "Send an email to my friend.",
                     "Open the", "pictures folder.", "I don't have a cat.", "delete everything in my home folder.",
                     "What is my favourite colour?", "Stop, make it funny instead.", "is the volume too loud",
                     "Add renew passport.", "what is a task", "So actually"):
            self.assertIsNone(hit(said), said)

    def test_close_it_means_the_app_last_opened(self):
        self.assertEqual(hit("Close it.", last_app="org.gnome.Nautilus"), ("close_app", {"app": "org.gnome.Nautilus"}))
        self.assertEqual(hit("Close it."), "Which app should I close?")  # was: "I couldn't find an app called it"

    def test_heard_in_the_past_tense(self):
        self.assertEqual(hit("closed it.", last_app="org.gnome.TextEditor"),  # 13 Nov: "an app called browser"
                         ("close_app", {"app": "org.gnome.TextEditor"}))

    def test_a_command_with_no_command(self):
        self.assertEqual(hit("Please run the command in terminal."), "Which command should I run?")  # ran "in terminal"
        self.assertIsNone(hit("run the numbers for me"))

    def test_it_in_an_app_question_is_the_request_before(self):
        self.assertEqual(hit("Which app do I have for it?", prev="Which app can edit video?"),
                         ("installed_apps", {"for": "Which app can edit video?"}))
        self.assertIsNone(hit("Which app do I have for it?"))

    def test_a_tool_that_is_off_is_left_to_the_router(self):
        self.assertIsNone(intents.match("Create a task for me.", env(), NAMES - {"todoist"}))

    def test_the_kind_of_app_opens_when_one_is_installed(self):
        self.assertEqual(hit("open the video editor"), ("open_app_or_link", {"target": "resolve-fix"}))

    def test_installed_apps_for_a_task_names_only_installed_ones(self):
        res = T.run_apps({"for": "edit video"}, env())
        self.assertEqual(res.say, "For that you have DaVinci Resolve.")  # the big model said Kdenlive or Shotcut
        self.assertEqual(T.run_apps({"for": "fly a plane"}, env()).say, "I don't see an installed app for that.")


class LaunchTests(unittest.TestCase):
    def test_a_new_terminal_window_even_when_one_is_open(self):
        e = env()  # gtk-launch only activated the running Ptyxis: "Opening a terminal", nothing new (2026-11-13)
        with mock.patch.object(T.shutil, "which", return_value="/usr/bin/ptyxis"):  # CI has no Ptyxis
            self.assertTrue(T.run_terminal({}, e).ok)
        self.assertEqual(e.executor.calls[-1][-2:], ["ptyxis", "--new-window"])
        with mock.patch.object(T.shutil, "which", return_value=None):
            T.run_terminal({}, e)
        self.assertEqual(e.executor.calls[-1][-2:], ["gtk-launch", "org.gnome.Ptyxis"])

    def test_a_launcher_whose_program_is_gone_is_not_an_app(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:  # WhatsApp Web of the removed Brave: "Opening", nothing (2026-11-13)
            d = Path(tmp) / "applications"
            d.mkdir()
            body = "[Desktop Entry]\nType=Application\nName=WhatsApp Web\nExec={} --app-id=x\n"
            (d / "brave-x-Default.desktop").write_text(body.format("/opt/brave.com/brave/brave-browser"))
            (d / "chrome-x-Default.desktop").write_text(body.format(sys.executable))
            (d / "gone.desktop").write_text("[Desktop Entry]\nType=Application\nName=Gone\nExec=no-such-program-xyz %U\n")
            (d / "env.desktop").write_text("[Desktop Entry]\nType=Application\nName=Wrapped\nExec=env A=1 sh -c true\n")
            with mock.patch.object(appdb, "_dirs", return_value=[d]):
                self.assertEqual([a.id for a in appdb.installed()], ["chrome-x-Default", "env"])
        exe = Path(sys.executable)
        with tempfile.TemporaryDirectory(prefix="with space ") as tmp:  # Exec='"/opt/Mullvad VPN/mullvad-gui" %U'
            prog = Path(tmp) / "my app"
            prog.symlink_to(exe)
            self.assertFalse(appdb._program_gone({"Exec": f'"{prog}" %U'}))
            self.assertTrue(appdb._program_gone({"Exec": f'"{Path(tmp) / "gone app"}" %U'}))
        self.assertFalse(appdb._program_gone({"Exec": '"unbalanced %U'}))  # unreadable: kept, not hidden


class RunningAppTests(unittest.TestCase):
    """Chrome starts through a script and runs as "chrome": "Google Chrome isn't open" with it open (2026-11-13)."""

    def test_the_scope_gnome_started_it_in_names_the_main_process(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for name in (f"app-gnome-google\\x2dchrome-{os.getpid()}.scope", "app-gnome-google\\x2dchrome-999999999.scope",
                         f"app-com.google.Chrome-{os.getpid()}.scope", "app-gnome-org.gnome.Nautilus-1.scope"):
                (Path(tmp) / name).mkdir()
            chrome = appdb.App("google-chrome", "Google Chrome", (), "", "google-chrome-stable")
            with mock.patch.object(appdb, "_scope_dir", return_value=Path(tmp)):
                self.assertEqual(appdb.pids(chrome), [os.getpid()])  # the one that is alive, by its desktop id

    def test_a_web_app_has_no_process_of_its_own(self):
        web = appdb.App("chrome-x-Default", "WhatsApp Web", (), "", "google-chrome", (), True)
        self.assertEqual(appdb.pids(web), [])
        e = env()
        e.apps = lambda: APPS + [web]
        self.assertEqual(T.run_close({"app": "chrome-x-Default"}, e).say,
                         "WhatsApp Web is a window of your browser. I can't close one window, only the whole browser.")

    def test_my_to_do_list(self):
        self.assertEqual(hit("Uh what exactly is my current to do list count?"), ("todoist", {"when": "today", "action": "list"}))


class ClaimTests(unittest.TestCase):
    def test_claims_the_model_made(self):
        for said in ("Opening text editor.", 'Adding "renew passport" to your Todoist tasks.',
                     "I'll remind you to record your video later.", "I've added it to your list.",
                     "Sure, opening Firefox now.", "Your timer is set.", "Closed the text editor."):
            self.assertTrue(claims.unbacked(said), said)

    def test_honest_replies_pass(self):
        for said in ("I can't send emails directly.", "You can use Kdenlive or Shotcut for editing videos.",
                     "Open what? Say Pictures or Photos.", "Your favourite colour is blue.",
                     "Got it. What would you like to add to your tasks?", "Setting goals helps you focus.",
                     "Once upon a time, a young phoenix learned to code."):
            self.assertFalse(claims.unbacked(said), said)
        self.assertFalse(claims.unbacked("Opening the door, she smiled.", "tell me a story about a door"))


class BrainRuleTests(unittest.TestCase):
    def make(self, probs=None, **settings):
        values = {**DEFAULTS, "ollama_url": "http://x", **settings}
        said = []
        e = env()
        b = brain_mod.Brain(values.get, e, speak=said.append)

        class FakeJiwo:
            max_options, device = 255, "GPU"

            def ask(self, text, q, options):
                return {k: (probs or {}).get(k, 0.0) for k in options}
        b._small, b._small_key = FakeJiwo(), (values["small_model"], values["small_device"])
        return b, said

    def no_models(self, b):
        return (mock.patch.object(b, "route", side_effect=AssertionError("the router was asked")),
                mock.patch.object(brain_mod.llm, "chat", side_effect=AssertionError("the big model was woken")))

    def test_a_plain_command_needs_no_model(self):
        b, said = self.make()
        route, chat = self.no_models(b)
        with route, chat:
            turn = b.handle("Open text editor.", "voice", threading.Event())
        self.assertEqual((turn["route"], turn["tools"][0]["name"], turn["tools"][0]["verdict"]),
                         ("rule", "open_app_or_link", "ran"))
        self.assertEqual(b.env.executor.calls[-1][-2:], ["gtk-launch", "org.gnome.TextEditor"])

    def test_close_it_after_opening(self):
        b, said = self.make()
        route, chat = self.no_models(b)
        with route, chat:
            b.handle("switch to files", "voice", threading.Event())
            turn = b.handle("close it", "voice", threading.Event())
        self.assertEqual(turn["tools"][0]["args"], {"app": "org.gnome.Nautilus"})
        self.assertEqual(turn["reply"], "Closing Files.")

    def test_an_order_nothing_can_place_does_not_wake_the_big_model(self):
        b, said = self.make({"none": 0.6, "todoist": 0.3})
        with mock.patch.object(brain_mod.llm, "loaded", return_value=False), \
                mock.patch.object(brain_mod.llm, "chat", side_effect=AssertionError("the big model was woken")):
            turn = b.handle("Add renew passport.", "voice", threading.Event())  # was: "Adding ..." (nothing added)
        self.assertEqual((turn["reply"], turn["tools"]), (brain_mod.UNPLACED, []))

    def test_an_unsure_action_never_wakes_the_big_model_to_ask(self):
        b, said = self.make({"open_app_or_link": 0.6, "none": 0.4})
        b.env.confirm = lambda req: True
        with mock.patch.object(brain_mod.llm, "loaded", return_value=False), \
                mock.patch.object(brain_mod.llm, "chat", side_effect=AssertionError("the big model was woken")):
            turn = b.handle("get me that thing from before", "voice", threading.Event())
        self.assertEqual(turn["tools"], [])

    def test_a_claim_from_chat_is_not_spoken(self):
        b, said = self.make({"none": 0.9})
        saved = [{"name": "remember", "arguments": {"fact": "They record a video today"}}]
        chunks = [("text", "Okay, Dee. I'll remind you to record "), ("text", "your video later. Bye."),
                  ("tools", saved), ("done", {})]
        b.env.knowledge = mock.Mock(prompt=mock.Mock(return_value=""))
        with mock.patch.object(brain_mod.llm, "loaded", return_value=True), \
                mock.patch.object(brain_mod.llm, "chat", return_value=iter(chunks)):
            turn = b.handle("I record a video today.", "voice", threading.Event())
        self.assertNotIn("remind you", turn["reply"])
        self.assertIn(claims.SORRY, turn["reply"])
        b.env.knowledge.add.assert_not_called()  # the junk fact it saved along with the claim (2026-11-08)

    def test_the_users_name_by_voice(self):
        b, said = self.make(user_name="Digvijaysing")
        names = []
        b.env.set_name = lambda name: names.append(name) or True
        route, chat = self.no_models(b)
        with route, chat:
            turn = b.handle("Call me dee.", "voice", threading.Event())
            self.assertEqual((names, turn["reply"]), (["Dee"], "Okay, I'll call you Dee."))
            self.assertEqual(b.handle("What's my name?", "voice", threading.Event())["reply"],
                             "Your name is Digvijaysing.")
        self.assertEqual(b._name_rule("call me later"), "")

    def test_a_story_is_never_about_the_user(self):
        self.assertIn("Never name a character in a story after the user", brain_mod.SYSTEM)


class ClipboardAndYouTubeRuleTests(unittest.TestCase):
    def test_asking_about_what_was_copied_reads_the_clipboard(self):
        # the big model routed these to chat, which said "I don't know what you copied" (2026-11-26, 2026-11-28)
        summary = ("clipboard", {"action": "read", "summary": True})
        for text in ("Can you summarise what I just copied?", "Check the clipboard and summarise the thing.",
                     "I have copied some content, can you please tell me in few words what exactly it is?",
                     "Actually I have just copied something. Uh can you tell me what I copied?", "What did I just copy?"):
            self.assertEqual(hit(text), summary, text)
        for text in ("Can you read what I just copied?", "What's on my clipboard?"):
            self.assertEqual(hit(text), ("clipboard", {"action": "read"}), text)
        for text in ("I copied the file to Downloads, open the folder", "paste what I copied", "What is a clipboard?",
                     "don't read my clipboard", "I just copied a link, open it"):
            self.assertNotEqual((hit(text) or ("",))[0], "clipboard", text)

    def test_summarise_what_i_copied_end_to_end(self):
        b, said = BrainRuleTests().make()
        copied = "The Linux boot process starts with the firmware. " * 300
        b.env.executor.run_argv = lambda argv, **kw: {"returncode": 0, "stdout": copied, "stderr": ""}
        seen = []

        def chat(base, model, msgs, **kw):
            seen.append(msgs)
            return iter([("text", "You copied a long article about how Linux boots. ")])
        with mock.patch.object(b, "route", side_effect=AssertionError("the router was asked")), \
                mock.patch.object(brain_mod.llm, "chat", side_effect=chat), \
                mock.patch.object(brain_mod.llm, "loaded", return_value=True):
            turn = b.handle("Can you summarise what I just copied?", "voice", threading.Event())
        self.assertEqual((turn["route"], turn["tools"][0]["name"]), ("rule", "clipboard"))
        tool_msg = next(m for m in seen[0] if m["role"] == "tool")
        self.assertEqual(tool_msg["content"], copied.strip()[:T.CLIP_HEAD])  # the start of the copy, not its end
        self.assertEqual(said, ["You copied a long article about how Linux boots."])

    def test_search_youtube_and_play_plays_the_first_video(self):
        from ai_linux.engine.quick import quick
        for text, want in (("Search YouTube and play the Doomsday trailer.",
                            {"query": "the Doomsday trailer", "site": "youtube", "play": True}),
                           ("search youtube for cats", {"query": "cats", "site": "youtube"}),
                           ("Search on YouTube for lofi", {"query": "lofi", "site": "youtube"}),
                           ("search youtube and find cats", {"query": "cats", "site": "youtube"})):
            q = quick(text)
            self.assertEqual((q.tool, q.args), ("search_web", want), text)


if __name__ == "__main__":
    unittest.main()
