import json
import os
import re
import sys
import unittest

from mobile_rtl_lint.model import RULES

from test_rtl_lint import ProjectCase

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "docs"))


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
        return handle.read()


class DocumentationTests(ProjectCase):
    def test_rule_tables_match_the_code(self):
        rows = re.findall(r"^\| `([a-z-]+)` \| (error|warning|off) \|", read("README.md"), re.M)
        self.assertEqual(sorted(rows), sorted((rule.id, rule.severity) for rule in RULES.values()))

    def test_links_inside_the_page(self):
        text = read("README.md")
        headings = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", text, re.M)}
        self.assertLessEqual(set(re.findall(r"\]\(#([\w-]+)\)", text)), headings)
        for path in re.findall(r"\]\((?!#|https?:)([^)]+)\)", text):
            self.assertTrue(os.path.exists(os.path.join(ROOT, path)), path)

    def test_example_config(self):
        self.write(".rtl-lint.json", re.search(r"```json\n(.*?)```", read("README.md"), re.S).group(1))
        for path in ("app/src/main/res/layout/a_skeleton.xml", "app/src/debug/res/layout/a.xml", "x/ThirdParty/b.xml"):
            self.write(path, '<TextView android:text="Hello"/>')
        self.assertEqual(self.cli()[0], 0)
        self.write("app/src/main/res/layout/a.xml", '<TextView android:text="Hello"/>')
        self.assertEqual(self.cli()[0], 1)

    def test_before_and_after_examples(self):
        def swift(code):
            self.write("App/A.swift", code)
            return self.rules()

        def layout(attribute):
            self.write("app/src/main/res/layout/a.xml", f"<View {attribute}/>")
            return self.rules()

        self.ios('"a" = "Hello %@";\n"b" = "%d lessons for %@";', '"a" = "مرحبا @%";\n"b" = "%@ لديه %d";')
        self.assertEqual(self.rules(), ["placeholder-mismatch"] * 2)
        self.ios('"a" = "Hello %@";\n"b" = "%d lessons for %@";', '"a" = "مرحبا %@";\n"b" = "%2$@ لديه %1$d";')
        self.assertEqual(self.rules(), [])
        self.assertEqual(swift('Image(systemName: "chevron.left")'), ["unmirrored-icon"])
        self.assertEqual(swift('Image(systemName: "chevron.backward")'), [])
        self.assertEqual(swift('Text("Edit profile")'), ["hardcoded-text"])
        self.assertEqual(swift("view.leftAnchor"), ["physical-layout"])
        self.assertEqual(swift("view.leadingAnchor"), [])
        self.assertEqual(layout('android:paddingLeft="8dp"'), ["physical-layout"])
        self.assertEqual(layout('android:paddingStart="8dp"'), [])
        self.write("app/A.kt", "Icon(Icons.Default.ArrowBack)")
        self.assertEqual(self.rules(), ["unmirrored-icon"])
        self.write("app/A.kt", "Icon(Icons.AutoMirrored.Filled.ArrowBack)")
        self.assertEqual(self.rules(), [])

    def test_skipped_folders(self):
        for folder in ("Pods", "Carthage", "build", "DerivedData", "AppTests", "app/src/test", "app/src/androidTest"):
            self.write(f"{folder}/A.swift", 'label.text = "Hello"')
        self.assertEqual(self.rules(), [])

    def test_screenshot_is_current(self):
        import make_screenshot

        self.assertEqual(read("docs/demo.svg"), make_screenshot.draw())


del ProjectCase

if __name__ == "__main__":
    unittest.main()
