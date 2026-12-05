import json
import shutil
import subprocess
import unittest

from app_config import ANSWER_PREFIX
from services.js_bridge import build_page_question, parse_page_answer


def _run_in_node(script: str, window: dict) -> list[str]:
    harness = (
        "const logs=[];const console={log:(m)=>logs.push(String(m))};"
        f"const window={json.dumps(window)};"
        f"{script};"
        "process.stdout.write(JSON.stringify(logs));"
    )
    output = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True)
    return json.loads(output.stdout)


class PageQuestionTest(unittest.TestCase):
    def test_answer_parsing(self):
        self.assertEqual(parse_page_answer(f"{ANSWER_PREFIX}ab12::ok"), ("ab12", "ok"))
        self.assertEqual(parse_page_answer(f"{ANSWER_PREFIX}ab12::"), ("ab12", ""))
        self.assertIsNone(parse_page_answer("GEOINROAD_APP::STATS::{}"))
        self.assertIsNone(parse_page_answer(f"{ANSWER_PREFIX}senza-separatore"))
        self.assertIsNone(parse_page_answer(None))

    @unittest.skipUnless(shutil.which("node"), "node non disponibile")
    def test_the_page_answers_through_the_console(self):
        body = "return window.GeoinroadApp&&window.GeoinroadApp.ready?'ok':'missing';"
        script = build_page_question("ab12", body)

        ready = _run_in_node(script, {"GeoinroadApp": {"ready": True}})
        missing = _run_in_node(script, {})

        self.assertEqual([parse_page_answer(m) for m in ready], [("ab12", "ok")])
        self.assertEqual([parse_page_answer(m) for m in missing], [("ab12", "missing")])

    @unittest.skipUnless(shutil.which("node"), "node non disponibile")
    def test_a_broken_question_still_answers(self):
        script = build_page_question("ab12", "return window.nonEsiste.campo;")
        self.assertEqual([parse_page_answer(m) for m in _run_in_node(script, {})], [("ab12", "error")])


if __name__ == "__main__":
    unittest.main()
