# mobile-rtl-lint

[![CI](https://github.com/m7amdelbana/mobile-rtl-lint/actions/workflows/ci.yml/badge.svg)](https://github.com/m7amdelbana/mobile-rtl-lint/actions/workflows/ci.yml)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
[![MIT license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Catch Arabic localization and right-to-left layout bugs in iOS and Android apps before your users do.**

![Terminal output listing RTL and localization problems found in the demo project](docs/demo.svg)

- **Both platforms:** Swift, SwiftUI, storyboards, Kotlin, Java, Compose and XML layouts
- **Every strings format:** `.strings`, `.stringsdict`, `.xcstrings` and Android XML resources
- **Nothing to set up:** no dependencies and no build, only Python 3.9 or later
- **Safe to run:** it reads your source files and never changes them

[Quick start](#quick-start) · [What it catches](#what-it-catches) · [Pull requests](#check-pull-requests) · [Existing projects](#add-it-to-an-existing-project) · [Rules](#rules) · [Configuration](#configuration) · [Limits](#limits)

## Quick start

```sh
pip install git+https://github.com/m7amdelbana/mobile-rtl-lint
mobile-rtl-lint path/to/your/app
```

Want to see it work first? Clone this repo and run `mobile-rtl-lint examples/demo`.

## What it catches

| You wrote | What goes wrong | Use instead |
| --- | --- | --- |
| `"مرحبا @%"` | The name never appears, because the placeholder is backwards | `"مرحبا %@"` |
| `"%@ لديه %d"` for `"%d … %@"` | Values are read as the wrong type and can crash the app | `"%2$@ لديه %1$d"` |
| Only `one` and `other` plurals | Arabic has six forms, so most counts read wrong | All six forms |
| `Image(systemName: "chevron.left")` | The back arrow points the wrong way in Arabic | `"chevron.backward"` |
| `view.leftAnchor` | The view stays on the left when the screen mirrors | `view.leadingAnchor` |
| `android:paddingLeft` | The padding stays on the left | `android:paddingStart` |
| `Icons.Default.ArrowBack` | The icon doesn't flip | `Icons.AutoMirrored.Filled.ArrowBack` |
| `Text("Edit profile")`, not in your strings files | Arabic users see English | Add the key and translate it |

## Check pull requests

Add `.github/workflows/rtl.yml`:

```yaml
name: RTL
on: pull_request
permissions:
  contents: read
jobs:
  rtl:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: m7amdelbana/mobile-rtl-lint@main
        with:
          baseline: rtl-baseline.json # optional
```

Problems appear as annotations on the files, with a table in the job summary. GitHub limits how many annotations it shows per step, so the log has the full list.

| Input | Default | Meaning |
| --- | --- | --- |
| `path` | `.` | Project folder to check |
| `config` | `.rtl-lint.json` in that folder | Config file |
| `baseline` | none | File with known problems to hide |
| `fail-on` | `error` | Fail the job on `error`, `warning` or `never` |

On another CI system, run the command directly. It exits with `0` when the check passes, `1` when it finds problems and `2` when an option or config is wrong.

## Add it to an existing project

An older app can have hundreds of problems. Record them once, commit the file, and you'll only hear about new ones:

```sh
mobile-rtl-lint --write-baseline rtl-baseline.json
mobile-rtl-lint --baseline rtl-baseline.json
```

Moving code within a file doesn't bring old problems back, because the baseline doesn't use line numbers. Run the first command again whenever you've fixed a batch.

## Rules

Errors fail the check by default. Warnings are shown but don't fail it, unless you use `--fail-on warning`.

### Translations

| Rule | Default | What it finds |
| --- | --- | --- |
| `parse-error` | error | A localization file that can't be read |
| `missing-language` | error | A strings table with no file for the target language |
| `missing-key` | error | A key with no translation |
| `placeholder-mismatch` | error | Wrong type, extra or reordered placeholders, and ones typed backwards (`@%`) |
| `array-size` | error | A string array with a different number of items |
| `plural-other` | error | A plural with no `other` form |
| `plural-forms` | warning | Missing plural forms (Arabic has six) |
| `placeholder-dropped` | warning | A translation that leaves out a value |
| `extra-key` | warning | A translated key that isn't in the base language |
| `duplicate-key` | warning | A key defined twice in one file |
| `empty-translation` | warning | An empty translation |
| `untranslated` | warning | A translation identical to the base text |
| `hardcoded-text` | warning | Text in code or layouts that isn't localized |

### Layout and icons

| Rule | Default | What it finds |
| --- | --- | --- |
| `supports-rtl` | error | An Android app that doesn't turn on `android:supportsRtl` |
| `physical-layout` | warning | `left`/`right` where `leading`/`trailing` or `start`/`end` is needed |
| `text-alignment` | warning | Text aligned to a fixed side |
| `unmirrored-icon` | warning | Back and forward icons that won't flip |
| `forced-ltr` | off | Views forced to left-to-right |

### Arabic text

| Rule | Default | What it finds |
| --- | --- | --- |
| `arabic-punctuation` | warning | `,` `;` `?` after Arabic text instead of `،` `؛` `؟` |
| `presentation-forms` | warning | Legacy characters such as `ﻻ`, which can break search |
| `bidi-balance` | warning | Bidirectional control characters that are never closed |
| `arabic-tashkeel` | off | Diacritics in Arabic text |
| `arabic-digits` | off | Digits that don't match the style you chose |

### Fewer false alarms

These are left alone on purpose:

- views pinned equally on the left and right, which look the same mirrored
- alignment and layout code just after an `isRTL` check
- SwiftUI and Compose previews
- SwiftUI text whose key is in your strings files
- Android strings marked `translatable="false"`, and ones with no words in them

## Configuration

Everything works without a config. To change something, add `.rtl-lint.json` to the project folder:

```json
{
  "base": "en",
  "targets": ["ar"],
  "exclude": ["ThirdParty", "*_skeleton.xml", "app/src/debug"],
  "ignoreKeys": ["brand_*"],
  "digits": "western",
  "rules": {
    "arabic-digits": "warning",
    "extra-key": "off",
    "hardcoded-text": "error"
  }
}
```

| Option | Meaning |
| --- | --- |
| `base` | The language your app is written in. On Android, this is always the `values` folder |
| `targets` | Languages to check. Plural forms are known for `ar`, `he`, `fa` and `ur` |
| `exclude` | Files and folders to skip. A name matches at any depth; a path starts from the project folder |
| `ignoreKeys` | Translation keys to skip |
| `digits` | `western` (123) or `arabic-indic` (١٢٣), used by `arabic-digits` |
| `rules` | Set any rule to `error`, `warning` or `off` |

Dependencies and build output, such as `Pods`, `Carthage`, `build` and `DerivedData`, are always skipped, and so are tests.

### Skip one place

```swift
phoneField.textAlignment = .left // rtl-lint:ignore text-alignment
```

| Comment | Skips |
| --- | --- |
| `rtl-lint:ignore` | Its own line |
| `rtl-lint:ignore-next-line` | The line after it |
| `rtl-lint:ignore-file` | The whole file |

Add one or more rule names, separated by commas, or leave them out to skip every rule. Android layouts can also use `tools:ignore="RtlHardcoded"` and `tools:ignore="HardcodedText"`, which cover child views too. String Catalogs can't hold comments, so use `ignoreKeys` for those.

## Command options

| Option | Meaning |
| --- | --- |
| `--format` | `text` (default), `json`, `github` or `sarif` |
| `--only` | Run only these rules, separated by commas |
| `--fail-on` | `error` (default), `warning` or `never` |
| `--config` | Use this config file |
| `--baseline` | Hide the problems recorded in this file |
| `--write-baseline` | Record current problems and exit |
| `--list-rules` | Show every rule |

## Limits

- It matches code patterns and doesn't compile your project, so text passed through your own helper functions is missed.
- Icons are judged by name, such as `ic_arrow_left`. An arrow with no direction in its name is skipped.
- Text inside storyboards and XIBs isn't checked for localization.
- Objective-C isn't supported.

It complements a real check in Arabic on a device; it doesn't replace one.

## Similar tools

[Locheck](https://github.com/Asana/locheck) checks keys and placeholders in iOS and Android translations. This project adds right-to-left layout, icon and Arabic text checks.

Building for the web? See [web-rtl-lint](https://github.com/m7amdelbana/web-rtl-lint), the sister project.

## Contributing

Found a false alarm or a bug it missed? [Open an issue](https://github.com/m7amdelbana/mobile-rtl-lint/issues) with the line of code that caused it. For a code change, please add a test:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests
python3 docs/make_screenshot.py # only if the demo output changed
```

## License

[MIT](LICENSE)
