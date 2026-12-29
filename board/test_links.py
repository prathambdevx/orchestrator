"""Links in questions, drafts and decisions are clickable, and text stays escaped. Run: python3 -m unittest test_links"""
import json, os, re, shutil, subprocess, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = "/Users/someone/Desktop/HTML View/plan.html"

def field(value):
    with open(os.path.join(HERE, "template.html")) as f:
        text = f.read()
    names = ("esc", "md", "weblinks", "pageLinks", "linked", "field")
    code = [m.group(0) for n in names for m in [re.search(r"^const %s = .*?;$(?=\n(?!  |\}))" % n, text, re.M | re.S)] if m]
    data = {"sessions": [{"name": "Darzi", "html": [{"path": PAGE}]}]}
    js = f"const D = {json.dumps(data)};\n" + "\n".join(code) + f"\nconsole.log(field('Question', {json.dumps(value)}));"
    r = subprocess.run([shutil.which("node") or shutil.which("bun"), "-e", js], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    return r.stdout

class Links(unittest.TestCase):
    def test_a_web_link_opens_in_a_new_tab(self):
        self.assertIn('<a href="https://x.slack.com/archives/C1/p2" target="_blank" rel="noopener noreferrer">https://x.slack.com/archives/C1/p2</a>', field("Thread: https://x.slack.com/archives/C1/p2"))

    def test_the_end_of_a_sentence_is_not_in_the_link(self):
        self.assertIn('href="https://a.b/c"', field("See (https://a.b/c). Next"))
        self.assertIn('href="https://a.b/c"', field('He wrote "https://a.b/c" there'))

    def test_a_link_keeps_its_query(self):
        self.assertIn('href="https://a.b/c?x=1&amp;y=2"', field("https://a.b/c?x=1&y=2"))

    def test_a_known_page_opens_from_its_short_path(self):
        out = field("Page: ~/Desktop/HTML View/plan.html")
        self.assertIn(f'data-file="{PAGE}" data-session="Darzi">~/Desktop/HTML View/plan.html</a>', out)

    def test_text_stays_escaped_and_other_schemes_stay_text(self):
        out = field('<img src=x onerror=alert(1)> javascript:alert(1) https://a.b/"onmouseover="x')
        self.assertNotIn("<img", out); self.assertNotIn('href="javascript', out); self.assertNotRegex(out, r'<a [^>]*onmouseover="')

if __name__ == "__main__":
    unittest.main()
