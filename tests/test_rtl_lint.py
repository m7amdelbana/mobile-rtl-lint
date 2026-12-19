import contextlib
import io
import json
import os
import tempfile
import unittest

from mobile_rtl_lint.cli import main
from mobile_rtl_lint.config import Config, ConfigError, load
from mobile_rtl_lint.engine import Project
from mobile_rtl_lint.lexer import Source

NS = 'xmlns:android="http://schemas.android.com/apk/res/android" xmlns:app="a" xmlns:tools="t"'


class ProjectCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name

    def write(self, path, content):
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as handle:
            handle.write(content if isinstance(content, bytes) else content.encode("utf-8"))

    def lint(self, **options):
        return Project(self.root, Config(**options)).run()

    def rules(self, **options):
        return sorted(finding.rule for finding in self.lint(**options))

    def ios(self, english, arabic):
        self.write("App/en.lproj/Localizable.strings", english)
        self.write("App/ar.lproj/Localizable.strings", arabic)

    def android(self, english, arabic):
        self.write("app/src/main/res/values/strings.xml", f"<resources>{english}</resources>")
        self.write("app/src/main/res/values-ar/strings.xml", f"<resources>{arabic}</resources>")

    def cli(self, *arguments):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = main([self.root, *arguments])
        return code, output.getvalue(), errors.getvalue()


class StringsTests(ProjectCase):
    def test_matching_tables_are_clean(self):
        self.ios('/* Title */\n"a" = "Hello %@";\n', '// عنوان\n"a" = "مرحبا %@";\n')
        self.assertEqual(self.rules(), [])

    def test_missing_and_extra_keys(self):
        self.ios('"a" = "One";\n"b" = "Two";', '"a" = "واحد";\n"c" = "ثلاثة";')
        findings = {f.rule: f for f in self.lint()}
        self.assertEqual(set(findings), {"missing-key", "extra-key"})
        self.assertEqual((findings["missing-key"].path, findings["missing-key"].line), ("App/en.lproj/Localizable.strings", 2))

    def test_missing_table(self):
        self.write("App/en.lproj/Localizable.strings", '"a" = "One";\n"b" = "Two";')
        self.assertEqual(self.rules(), ["missing-language"])

    def test_parse_error_reports_the_broken_line(self):
        self.ios('"a" = "One";', '"a" = "واحد"\n"b" = "اثنان";')
        finding = next(f for f in self.lint() if f.rule == "parse-error")
        self.assertEqual(finding.line, 1)

    def test_utf16_and_escapes(self):
        self.ios('"a" = "Say \\"hi\\" %d";'.encode("utf-16"), '"a" = "قل \\"أهلا\\" %d";'.encode("utf-16"))
        self.assertEqual(self.rules(), [])

    def test_duplicate_key_with_a_different_value(self):
        self.ios('"a" = "One";', '"a" = "واحد";\n"a" = "اثنان";')
        finding, = self.lint()
        self.assertEqual((finding.rule, finding.line), ("duplicate-key", 2))
        self.assertIn("different value", finding.message)

    def test_untranslated_and_empty(self):
        self.ios('"a" = "Try again";\n"b" = "Save";\n"c" = "PDF";', '"a" = "Try again";\n"b" = "";\n"c" = "PDF";')
        self.assertEqual(self.rules(), ["empty-translation", "untranslated"])

    def test_hand_made_plural_keys(self):
        self.ios(
            '"v.one" = "%d video";\n"v.other" = "%d videos";',
            '"v.one" = "فيديو واحد";\n"v.two" = "فيديوهان";\n"v.other" = "%d فيديو";',
        )
        self.assertEqual(self.rules(), [])


class PlaceholderTests(ProjectCase):
    def check(self, english, arabic):
        self.ios(f'"a" = "{english}";', f'"a" = "{arabic}";')
        return self.rules()

    def test_reordered_without_positions(self):
        self.assertEqual(self.check("%@ has %d", "%d لدى %@"), ["placeholder-mismatch"])

    def test_reordered_with_positions(self):
        self.assertEqual(self.check("%@ has %d", "%2$d لدى %1$@"), [])

    def test_typed_backwards(self):
        self.ios('"a" = "Enjoying %@?";', '"a" = "أعجبتك @%؟";')
        finding, = self.lint()
        self.assertEqual(finding.rule, "placeholder-mismatch")
        self.assertIn("backwards", finding.message)

    def test_dropped(self):
        self.assertEqual(self.check("Hello %@", "مرحبا"), ["placeholder-dropped"])

    def test_extra(self):
        self.assertEqual(self.check("Hello", "مرحبا %@"), ["placeholder-mismatch"])

    def test_percent_signs_are_not_placeholders(self):
        self.assertEqual(self.check("50% off and 10%% more", "خصم 50% و 10%% إضافي"), [])

    def test_android_text_placeholder_accepts_numbers(self):
        self.android('<string name="a">%1$d left</string>', '<string name="a">باقي %1$s</string>')
        self.assertEqual(self.rules(), [])


class PluralTests(ProjectCase):
    def test_android_plurals(self):
        item = '<item quantity="{}">{}</item>'
        self.android(
            '<plurals name="n">' + item.format("one", "%d day") + item.format("other", "%d days") + "</plurals>",
            '<plurals name="n">' + item.format("one", "يوم") + item.format("few", "%d أيام") + "</plurals>",
        )
        self.assertEqual(self.rules(), ["plural-forms", "plural-other"])

    def test_complete_arabic_plural(self):
        forms = "".join(f'<item quantity="{q}">%d يوم</item>' for q in ("zero", "one", "two", "few", "many", "other"))
        self.android('<plurals name="n"><item quantity="other">%d days</item></plurals>', f'<plurals name="n">{forms}</plurals>')
        self.assertEqual(self.rules(), [])

    def test_stringsdict(self):
        def table(forms):
            body = "".join(f"<key>{k}</key><string>{v}</string>" for k, v in forms.items())
            return (
                '<?xml version="1.0"?><plist version="1.0"><dict>\n<key>days</key><dict>'
                "<key>NSStringLocalizedFormatKey</key><string>%#@n@</string><key>n</key><dict>"
                "<key>NSStringFormatSpecTypeKey</key><string>NSStringPluralRuleType</string>"
                f"<key>NSStringFormatValueTypeKey</key><string>d</string>{body}</dict></dict></dict></plist>"
            )

        self.write("App/en.lproj/Localizable.stringsdict", table({"one": "%d day", "other": "%d days"}))
        self.write("App/ar.lproj/Localizable.stringsdict", table({"one": "يوم", "two": "يومان", "other": "%@ يوم"}))
        findings = {f.rule: f for f in self.lint()}
        self.assertEqual(set(findings), {"plural-forms", "placeholder-mismatch"})
        self.assertIn("zero, few, many", findings["plural-forms"].message)
        self.assertEqual(findings["plural-forms"].line, 2)

    def test_string_catalog(self):
        def unit(value, state="translated"):
            return {"stringUnit": {"state": state, "value": value}}

        catalog = {
            "sourceLanguage": "en",
            "version": "1.0",
            "strings": {
                "Hello %@": {"localizations": {"ar": unit("مرحبا %d")}},
                "Save": {},
                "Close": {"localizations": {"ar": unit("", "new")}},
                "Brand": {"shouldTranslate": False},
                "%lld days": {
                    "localizations": {
                        "ar": {"variations": {"plural": {"one": unit("يوم"), "other": unit("%lld يوم")}}}
                    }
                },
            },
        }
        self.write("App/Localizable.xcstrings", json.dumps(catalog, ensure_ascii=False, indent=2))
        self.assertEqual(self.rules(), ["missing-key", "missing-key", "placeholder-mismatch", "plural-forms"])


class AndroidResourceTests(ProjectCase):
    def test_untranslatable_strings_are_skipped(self):
        self.android(
            '<string name="id" translatable="false">Key</string><string name="f">%1$s %2$s</string>'
            '<string name="u">https://example.com</string><string name="a">Yes</string>',
            '<string name="a">نعم</string>',
        )
        self.assertEqual(self.rules(), [])

    def test_flavor_override_uses_the_main_translation(self):
        self.android('<string name="a">Yes</string>', '<string name="a">نعم</string>')
        self.write("app/src/staging/res/values/strings.xml", '<resources><string name="a">Yep</string></resources>')
        self.assertEqual(self.rules(), [])

    def test_array_size(self):
        self.android(
            '<string-array name="d"><item>Sun</item><item>Mon</item></string-array>',
            '<string-array name="d"><item>الأحد</item></string-array>',
        )
        self.assertEqual(self.rules(), ["array-size"])

    def test_regional_folder_counts_as_arabic(self):
        self.write("app/src/main/res/values/strings.xml", '<resources><string name="a">Yes</string></resources>')
        self.write("app/src/main/res/values-ar-rEG/strings.xml", '<resources><string name="a">نعم</string></resources>')
        self.assertEqual(self.rules(), [])


class ArabicTextTests(ProjectCase):
    def check(self, text, **options):
        self.ios('"a" = "Text";', f'"a" = "{text}";')
        return self.rules(**options)

    def test_punctuation(self):
        self.assertEqual(self.check("نعم, احفظ"), ["arabic-punctuation"])
        self.assertEqual(self.check("هل أنت متأكد?"), ["arabic-punctuation"])
        self.assertEqual(self.check("نعم، هل أنت متأكد؟ 1,500"), [])

    def test_presentation_forms(self):
        self.assertEqual(self.check("قيد اﻻنتظار"), ["presentation-forms"])
        self.assertEqual(self.check("محمد ﷺ"), [])

    def test_bidi_controls(self):
        self.assertEqual(self.check("رقم \u2066123"), ["bidi-balance"])
        self.assertEqual(self.check("رقم \u2066123\u2069"), [])

    def test_optional_style_rules(self):
        self.assertEqual(self.check("جارٍ ١٢"), [])
        rules = {"arabic-tashkeel": "warning", "arabic-digits": "warning"}
        self.assertEqual(self.check("جارٍ ١٢", rules=rules), ["arabic-digits", "arabic-tashkeel"])
        self.assertEqual(self.check("بقي %1$d و 5", rules=rules, digits="arabic-indic"), ["arabic-digits", "placeholder-mismatch"])


class SwiftTests(ProjectCase):
    def check(self, code, **options):
        self.write("App/View.swift", code)
        return self.rules(**options)

    def test_swiftui_text_is_matched_against_the_tables(self):
        self.ios('"Hello" = "Hello";\n"Hi %@" = "Hi %@";', '"Hello" = "مرحبا";\n"Hi %@" = "أهلا %@";')
        self.assertEqual(self.check('Text("Hello")\nText("Hi \\(name(of: "x"))")\nText(verbatim: "Debug")'), [])
        self.assertEqual(self.check('Text("Goodbye")'), ["hardcoded-text"])

    def test_uikit_text(self):
        self.assertEqual(self.check('label.text = "Try again"'), ["hardcoded-text"])
        self.assertEqual(self.check('label.text = "try_again".localized\nlabel.text = "-"'), [])

    def test_comments_and_previews_are_ignored(self):
        self.assertEqual(self.check('// label.text = "Hello"\n/* a /* b */ x.leftAnchor */\n#Preview {\n Text("Hello")\n}'), [])

    def test_anchors(self):
        self.assertEqual(self.check("a.leftAnchor.constraint(equalTo: b.rightAnchor)"), ["physical-layout"])
        self.assertEqual(self.check("a.leadingAnchor.constraint(equalTo: b.trailingAnchor)"), [])

    def test_symmetric_anchors_are_harmless(self):
        code = "a.leftAnchor.constraint(equalTo: b.leftAnchor, constant: 8).isActive = true\n"
        code += "a.rightAnchor.constraint(equalTo: b.rightAnchor, constant: -8).isActive = true"
        self.assertEqual(self.check(code), [])

    def test_alignment(self):
        self.assertEqual(self.check("label.textAlignment = .left"), ["text-alignment"])
        self.assertEqual(self.check("if isRTL {\n label.textAlignment = .right\n}"), [])

    def test_symbols(self):
        self.write("App/View.swift", 'Image(systemName: "chevron.left.circle.fill")')
        finding, = self.lint()
        self.assertIn("chevron.backward.circle.fill", finding.message)
        self.assertEqual(self.check('Image(systemName: "arrow.left.and.right")'), [])
        self.assertEqual(self.check('Image(systemName: "chevron.left").flipsForRightToLeftLayoutDirection(true)'), [])

    def test_forced_direction_is_opt_in(self):
        code = "view.semanticContentAttribute = .forceLeftToRight"
        self.assertEqual(self.check(code), [])
        self.assertEqual(self.check(code, rules={"forced-ltr": "warning"}), ["forced-ltr"])

    def test_storyboard(self):
        self.write(
            "App/Main.storyboard",
            '<document><view id="v"><constraints>'
            '<constraint firstItem="a" firstAttribute="left" secondItem="v" secondAttribute="left" constant="8" id="1"/>'
            '<constraint firstAttribute="right" secondItem="a" secondAttribute="right" constant="8" id="2"/>'
            '<constraint firstItem="b" firstAttribute="left" secondItem="v" secondAttribute="left" id="3"/>'
            '</constraints><label id="l" textAlignment="right"/></view></document>',
        )
        self.assertEqual(self.rules(), ["physical-layout", "text-alignment"])

    def test_image_direction(self):
        image = '{"images": [{"idiom": "universal"%s}]}'
        self.write("App/A.xcassets/back.imageset/Contents.json", image % "")
        self.write("App/A.xcassets/next_arrow.imageset/Contents.json", image % ', "language-direction": "left-to-right"')
        self.write("App/A.xcassets/arrow_up.imageset/Contents.json", image % "")
        finding, = self.lint()
        self.assertEqual((finding.rule, finding.subject), ("unmirrored-icon", "back"))


class AndroidSourceTests(ProjectCase):
    def layout(self, attributes):
        self.write("app/src/main/res/layout/a.xml", f"<TextView {NS}\n {attributes} />")
        return self.rules()

    def test_physical_attributes(self):
        self.assertEqual(self.layout('android:paddingLeft="8dp"'), ["physical-layout"])
        self.assertEqual(self.layout('android:gravity="left|center_vertical"'), ["physical-layout"])
        self.assertEqual(self.layout('app:layout_constraintLeft_toRightOf="@id/b"'), ["physical-layout"])

    def test_harmless_attributes(self):
        self.assertEqual(self.layout('android:paddingLeft="8dp" android:paddingStart="8dp"'), [])
        self.assertEqual(self.layout('android:paddingLeft="8dp" android:paddingRight="8dp"'), [])
        self.assertEqual(self.layout('android:paddingLeft="8dp" tools:ignore="RtlHardcoded"'), [])

    def test_ignores_are_inherited(self):
        child = '<TextView android:paddingLeft="8dp" android:text="Save"/>'
        self.write("app/src/main/res/layout/a.xml", f'<View {NS} tools:ignore="RtlHardcoded, HardcodedText">{child}</View>')
        self.assertEqual(self.rules(), [])
        self.write("app/src/main/res/layout/a.xml", f'<View {NS}><View tools:ignore="all"/>{child}</View>')
        self.assertEqual(self.rules(), ["hardcoded-text", "physical-layout"])

    def test_layout_text(self):
        self.assertEqual(self.layout('android:text="Save"'), ["hardcoded-text"])
        self.assertEqual(self.layout('android:text="@string/save" tools:text="Save"'), [])

    def test_compose(self):
        self.write(
            "app/src/main/java/A.kt",
            'fun A(n: Int) {\n Text("Total $n items")\n Text(stringResource(R.string.a))\n'
            " Text(text = s, textAlign = TextAlign.Left)\n Icon(Icons.Default.ArrowBack)\n"
            " Icon(Icons.AutoMirrored.Filled.ArrowBack)\n}\n@Preview\n@Composable\nfun P() {\n Text(\"Sample\")\n}",
        )
        self.assertEqual(self.rules(), ["hardcoded-text", "text-alignment", "unmirrored-icon"])

    def test_manifest(self):
        manifest = (
            f'<manifest {NS}><application %s><activity><intent-filter>'
            '<category android:name="android.intent.category.LAUNCHER"/></intent-filter></activity></application></manifest>'
        )
        self.write("app/src/main/AndroidManifest.xml", manifest % "")
        self.assertEqual(self.rules(), ["supports-rtl"])
        self.write("app/src/main/AndroidManifest.xml", manifest % 'android:supportsRtl="true"')
        self.assertEqual(self.rules(), [])

    def test_vector_drawables(self):
        self.write("app/src/main/res/drawable/ic_arrow_left.xml", f"<vector {NS}/>")
        self.assertEqual(self.rules(), ["unmirrored-icon"])
        self.write("app/src/main/res/drawable-ldrtl/ic_arrow_left.xml", f"<vector {NS}/>")
        self.assertEqual(self.rules(), [])


class LexerTests(unittest.TestCase):
    def literals(self, text, language):
        return [item.template for item in Source(text, language).literals]

    def test_swift_strings(self):
        self.assertEqual(self.literals('a("x \\(f("y")) z", #"raw \\(no) "q" "#, """\nm\n""")', "swift"), ["x \0 z", 'raw \\(no) "q" ', "\nm\n"])

    def test_kotlin_strings(self):
        self.assertEqual(self.literals("""a('"', "x ${f("y")} $z", "//no")""", "kotlin"), ["x \0 \0", "//no"])

    def test_code_keeps_its_length(self):
        text = 'let a = "b" // c\nlet d = "unterminated\nlet e = 1'
        source = Source(text, "swift")
        self.assertEqual(len(source.code), len(text))
        self.assertIn("let e = 1", source.code)


class RobustnessTests(ProjectCase):
    def test_broken_symlink_is_skipped(self):
        self.ios('"a" = "Yes";', '"a" = "نعم";')
        os.symlink("/nowhere/at/all.swift", os.path.join(self.root, "App/Gone.swift"))
        os.symlink("/nowhere/at/all.strings", os.path.join(self.root, "App/en.lproj/Gone.strings"))
        self.assertEqual(self.rules(), [])

    def test_damaged_files_are_reported(self):
        self.ios(b"bplist00garbage", b"\xff\xfe\x00")
        self.assertEqual(self.rules(), ["parse-error", "parse-error"])

    def test_unexpected_catalog_shape_is_reported(self):
        self.write("App/Localizable.xcstrings", '{"sourceLanguage": "en", "strings": {"a": []}}')
        self.assertEqual(self.rules(), ["parse-error"])

    def test_damaged_translation_is_reported_once(self):
        self.ios('"a" = "One";\n"b" = "Two";', '"a" = "واحد"\n"b" = "اثنان";')
        self.assertEqual(self.rules(), ["parse-error"])
        self.ios('"a" = "One"\n"b" = "Two";', '"a" = "واحد";')
        self.assertEqual(self.rules(), ["parse-error"])

    def test_empty_translation_file(self):
        self.ios('"a" = "One";\n"b" = "Two";', "")
        self.assertEqual(self.rules(), ["missing-key", "missing-key"])

    def test_unknown_xml_encoding(self):
        self.write("app/src/main/res/values/strings.xml", '<?xml version="1.0" encoding="nope"?><resources/>')
        self.assertEqual(self.rules(), ["parse-error"])

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "needs file permissions")
    def test_unreadable_file_gives_a_clear_error(self):
        self.write("App/A.swift", "x")
        os.chmod(os.path.join(self.root, "App/A.swift"), 0)
        code, _, errors = self.cli()
        self.assertEqual(code, 2)
        self.assertIn("A.swift", errors)

    def test_unwritable_baseline(self):
        code, _, errors = self.cli("--write-baseline", os.path.join(self.root, "absent/baseline.json"))
        self.assertEqual(code, 2)
        self.assertIn("baseline.json", errors)


class ReviewTests(ProjectCase):
    def catalog(self, strings):
        self.write("App/Localizable.xcstrings", json.dumps({"sourceLanguage": "en", "strings": strings}, ensure_ascii=False))

    def test_catalog_source_text_marked_new(self):
        def unit(value, state):
            return {"stringUnit": {"state": state, "value": value}}

        both = {"en": unit("%1$@ and %2$@", "new"), "ar": unit("%1$@ و%2$d", "translated")}
        self.catalog({"k": {"localizations": both}, "Yes": {"localizations": {"ar": unit("نعم", "translated")}}})
        self.assertEqual(self.rules(), ["placeholder-mismatch"])

    def test_untranslatable_catalog_key_is_not_hardcoded(self):
        self.catalog({"Brand Name": {"shouldTranslate": False}})
        self.write("App/A.swift", 'Text("Brand Name")')
        self.assertEqual(self.rules(), [])

    def test_percent_sign_in_swiftui_text(self):
        self.ios('"Save 50%% now" = "Save 50%% now";', '"Save 50%% now" = "وفر 50%% الآن";')
        self.write("App/A.swift", 'Text("Save 50% now")')
        self.assertEqual(self.rules(), [])

    def test_percent_followed_by_a_word(self):
        self.ios('"a" = "Get 50%-off or 20%off";', '"a" = "خصم 50% أو 20%";')
        self.assertEqual(self.rules(), [])
        self.ios('"a" = "%.1fkm in %dmin";', '"a" = "%.1f كم في %d د";')
        self.assertEqual(self.rules(), [])

    def test_ignored_keys_skip_every_translation_rule(self):
        self.ios('"brand_a" = "Yes";', '"brand_a" = "نعم,";\n"brand_a" = "لا";')
        self.assertEqual(self.lint(ignore_keys=["brand_*"]), [])

    def test_exclude_matches_a_folder_name_anywhere(self):
        self.write("App/Sources/ThirdParty/A.swift", 'label.text = "Hello"')
        self.assertEqual(self.lint(exclude=["ThirdParty"]), [])
        self.assertEqual(self.lint(exclude=["App/Sources/ThirdParty/"]), [])
        self.assertEqual(self.rules(exclude=["Third"]), ["hardcoded-text"])

    def test_compose_text_after_other_arguments(self):
        self.write("app/A.kt", 'fun a() {\n Text(\n modifier = Modifier,\n text = "Hello there",\n )\n val text = "Hello there"\n}')
        self.assertEqual(self.rules(), ["hardcoded-text"])

    def test_supports_rtl_from_a_resource(self):
        self.write(
            "app/src/main/AndroidManifest.xml",
            f'<manifest {NS}><application android:supportsRtl="@bool/rtl"><activity><intent-filter>'
            '<category android:name="android.intent.category.LAUNCHER"/></intent-filter></activity></application></manifest>',
        )
        self.assertEqual(self.rules(), [])

    def test_sarif_paths_are_valid_uris(self):
        self.write("My App/A.swift", 'label.text = "Hello"')
        document = json.loads(self.cli("--format", "sarif")[1])
        uri = document["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
        self.assertTrue(uri.endswith("My%20App/A.swift"), uri)


class CommandTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.ios('"a" = "Yes";\n"b" = "No";', '"a" = "نعم,";')

    def test_exit_codes(self):
        self.assertEqual(self.cli()[0], 1)
        self.assertEqual(self.cli("--fail-on", "never")[0], 0)
        self.assertEqual(self.cli("--only", "arabic-punctuation")[0], 0)
        self.assertEqual(self.cli("--only", "arabic-punctuation", "--fail-on", "warning")[0], 1)
        self.assertEqual(self.cli("--only", "nope")[0], 2)

    def test_formats(self):
        self.assertEqual(len(json.loads(self.cli("--format", "json")[1])["findings"]), 2)
        self.assertEqual(len(json.loads(self.cli("--format", "sarif")[1])["runs"][0]["results"]), 2)
        self.assertIn("title=missing-key::", self.cli("--format", "github")[1].split("\n")[0])

    def test_baseline_hides_only_known_problems(self):
        baseline = os.path.join(self.root, "baseline.json")
        self.assertEqual(self.cli("--write-baseline", baseline)[0], 0)
        self.assertEqual(self.cli("--baseline", baseline)[0], 0)
        self.ios('\n\n"a" = "Yes";\n"b" = "No";\n"c" = "New";', '"a" = "نعم,";')
        code, output, _ = self.cli("--baseline", baseline)
        self.assertEqual(code, 1)
        self.assertIn("'c'", output)
        self.assertNotIn("'b'", output)

    def test_config(self):
        self.write(".rtl-lint.json", '{"rules": {"missing-key": "off"}, "ignoreKeys": ["x*"]}')
        self.assertEqual(self.cli()[0], 0)
        self.write(".rtl-lint.json", '{"rulez": {}}')
        code, _, errors = self.cli()
        self.assertEqual(code, 2)
        self.assertIn("rulez", errors)
        with self.assertRaises(ConfigError):
            load(os.path.join(self.root, "absent.json"))

    def test_inline_ignores(self):
        self.ios('"a" = "Yes";\n"b" = "No"; // rtl-lint:ignore missing-key', '// rtl-lint:ignore-next-line\n"a" = "نعم,";')
        self.assertEqual(self.lint(), [])
        self.ios('"a" = "Yes";\n"b" = "No"; // rtl-lint:ignore extra-key', '/* rtl-lint:ignore-file */\n"a" = "نعم,";')
        self.assertEqual(self.rules(), ["missing-key"])

    def test_exclude(self):
        self.assertEqual(self.lint(exclude=["App"]), [])


if __name__ == "__main__":
    unittest.main()
