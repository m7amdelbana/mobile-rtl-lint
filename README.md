# mobile-rtl-lint

Find Arabic localization and right-to-left layout problems in iOS and Android projects, before your users do.

- Reads `.strings`, `.stringsdict`, `.xcstrings` and Android `strings.xml`
- Checks Swift, SwiftUI, storyboards, Kotlin, Java, Compose and XML layouts
- No dependencies: only Python 3.9 or later
- No build needed: it reads your source files and never changes them

```
ios/ProfileView.swift
      6  warning  SF Symbol 'chevron.left' doesn't mirror; use 'chevron.backward'  unmirrored-icon
      8  warning  "Edit profile" isn't localized  hardcoded-text

ios/ar.lproj/Localizable.strings
      1  error    'welcome' has a placeholder typed backwards: '@%'  placeholder-mismatch
      2  error    'lessons_left' argument 1 is object, but integer in the base text  placeholder-mismatch

ios/en.lproj/Localizable.strings
      4  error    'sign_out' has no 'ar' translation  missing-key
```

## Use it

```sh
pip install git+https://github.com/m7amdelbana/mobile-rtl-lint
mobile-rtl-lint path/to/project
```

To see it work, run `mobile-rtl-lint examples/demo` in this repo.

### On pull requests

```yaml
name: RTL
on: pull_request
permissions:
  contents: read
jobs:
  rtl:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: m7amdelbana/mobile-rtl-lint@main
```

Problems show up as annotations on the changed files, with a table in the job summary. GitHub limits how many annotations it shows per step, so the log has the full list.

Inputs: `path`, `config`, `baseline` and `fail-on` (`error`, `warning` or `never`).

### In an existing project

Record today's problems once, commit the file, and only new problems will be reported:

```sh
mobile-rtl-lint --write-baseline rtl-baseline.json
mobile-rtl-lint --baseline rtl-baseline.json
```

## Rules

| Rule | Default | What it finds |
| --- | --- | --- |
| `parse-error` | error | A localization file that can't be read |
| `missing-language` | error | A strings table with no file for the target language |
| `missing-key` | error | A key with no translation |
| `placeholder-mismatch` | error | Wrong type, extra or reordered placeholders, and ones typed backwards (`@%`) |
| `array-size` | error | A string array with a different number of items |
| `plural-other` | error | A plural with no `other` form |
| `supports-rtl` | error | An Android app without `android:supportsRtl="true"` |
| `plural-forms` | warning | Missing plural forms (Arabic has six) |
| `placeholder-dropped` | warning | A translation that leaves out a value |
| `extra-key` | warning | A translated key that isn't in the base language |
| `duplicate-key` | warning | A key defined twice in one file |
| `empty-translation` | warning | An empty translation |
| `untranslated` | warning | A translation identical to the base text |
| `arabic-punctuation` | warning | `,` `;` `?` after Arabic text instead of `،` `؛` `؟` |
| `presentation-forms` | warning | Legacy characters such as `ﻻ`, which can break search |
| `bidi-balance` | warning | Bidirectional control characters that are never closed |
| `hardcoded-text` | warning | Text in code or layouts that isn't localized |
| `physical-layout` | warning | `left`/`right` where `leading`/`trailing` or `start`/`end` is needed |
| `text-alignment` | warning | Text aligned to a fixed side |
| `unmirrored-icon` | warning | Back and forward icons that won't flip |
| `forced-ltr` | off | Views forced to left-to-right |
| `arabic-tashkeel` | off | Diacritics in Arabic text |
| `arabic-digits` | off | Digits that don't match the style you chose |

Some things are left alone on purpose: views pinned equally on the left and right, code inside an `isRTL` check, SwiftUI previews, and SwiftUI text whose key is in your strings tables.

## Configure

Add `.rtl-lint.json` to the project folder. Every option is optional:

```json
{
  "base": "en",
  "targets": ["ar"],
  "exclude": ["ThirdParty", "*/debug/*"],
  "ignoreKeys": ["brand_*"],
  "digits": "western",
  "rules": {
    "arabic-digits": "warning",
    "extra-key": "off",
    "hardcoded-text": "error"
  }
}
```

`targets` also accepts other languages, such as `he`, `fa` and `ur`. `digits` is `western` or `arabic-indic`.

To skip one place, use a comment:

```swift
phoneField.textAlignment = .left // rtl-lint:ignore text-alignment
```

`rtl-lint:ignore-next-line` and `rtl-lint:ignore-file` work too. Leave out the rule name to ignore every rule. In layouts, `tools:ignore="RtlHardcoded"` and `tools:ignore="HardcodedText"` are respected.

## Options

| Option | Meaning |
| --- | --- |
| `--format` | `text`, `json`, `github` or `sarif` |
| `--only` | Run only these rules, separated by commas |
| `--fail-on` | `error` (default), `warning` or `never` |
| `--list-rules` | Show every rule |

Exit codes: `0` passed, `1` problems found, `2` wrong options or config.

## Limits

- It matches code patterns and doesn't compile your project, so text passed through your own helper functions is missed.
- Icons are judged by name, such as `ic_arrow_left`. An arrow with no direction in its name is skipped.
- Text inside storyboards and XIBs isn't checked for localization.
- Objective-C isn't supported.

## Similar tools

[Locheck](https://github.com/Asana/locheck) checks keys and placeholders in iOS and Android translations. This project adds right-to-left layout, icon and Arabic text checks.

## Develop

```sh
PYTHONPATH=src python3 -m unittest discover -s tests
```

## License

MIT
