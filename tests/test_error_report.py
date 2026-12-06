"""
Tests for the report of a failed build, the text copied from the error palette to paste into an issue.
"""

import os
import importlib.util


def _load_error_report():
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(project_root, "lib", "errorReport.py")
    spec = importlib.util.spec_from_file_location("errorReport", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


errorReport = _load_error_report()


def _failure():
    def build():
        raise ValueError("wall too thin")
    try:
        build()
    except ValueError as err:
        return err


def _report(config='{"generator": "bin"}\n'):
    return errorReport.createReport(
        "Gridfinity bin failed",
        _failure(),
        config,
        [["Add-in version", "2.2.0.0"], ["Fusion version", "2.0.1"]],
    )


def test_message_is_the_last_traceback_line():
    assert errorReport.errorMessage(_failure()) == "ValueError: wall too thin"


def test_report_has_the_error_with_where_it_failed():
    report = _report()
    assert report["message"] == "ValueError: wall too thin"
    assert report["trace"].startswith("Traceback (most recent call last):")
    assert "in build" in report["trace"]
    assert report["trace"].endswith("ValueError: wall too thin")


def test_text_has_versions_trace_and_config():
    text = _report()["text"]
    assert text.startswith("**Gridfinity bin failed**: `ValueError: wall too thin`")
    assert "- Add-in version: 2.2.0.0" in text
    assert "- Fusion version: 2.0.1" in text
    assert "in build" in text
    assert '```json\n{"generator": "bin"}\n```' in text


def test_text_leaves_out_what_could_not_be_read():
    text = _report(config=None)["text"]
    assert "<summary>Config</summary>" not in text
    assert "<summary>Stack trace</summary>" in text


def _fields(url):
    import urllib.parse
    return {name: values[0] for (name, values) in urllib.parse.parse_qs(urllib.parse.urlparse(url).query).items()}


def _defaults():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", "defaultSettings.py")
    spec = importlib.util.spec_from_file_location("defaultSettings", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.SETTINGS


def _binConfig(**changed):
    import json
    return json.dumps({"generator": "bin", "generatorVersion": "2.4.2.0", "settings": {**_defaults()["bin"], **changed}}, indent=4) + "\n"


def _noise(length, seed=1):
    import random
    rng = random.Random(seed)
    return "".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(length))


# the trace of issue 229, a Windows install with Python 3.13 marks under the code
ISSUE_229_TRACE = r"""Traceback (most recent call last):
  File "C:\Users/monca/AppData/Roaming/Autodesk/ApplicationPlugins/GridfinityGenerator.bundle/Contents\commands\commandCreateBin\entry.py", line 1309, in generateBin
    builtBodies = binBuilder.buildBin(des, state, settings)
  File "C:\Users/monca/AppData/Roaming/Autodesk/ApplicationPlugins/GridfinityGenerator.bundle/Contents\commands\commandCreateBin\binBuilder.py", line 389, in buildBin
    binBody = createGridfinityBinBody(
        binBodyInput,
        gridfinityBinComponent,
    )
  File "C:\Users/monca/AppData/Roaming/Autodesk/ApplicationPlugins/GridfinityGenerator.bundle/Contents\lib\gridfinityUtils\binBodyGenerator.py", line 214, in createGridfinityBinBody
    [compartmentMerges, compartmentCuts, compartmentHollowCuts] = createCompartment(
                                                                  ~~~~~~~~~~~~~~~~~^
        input.wallThickness,
        ^^^^^^^^^^^^^^^^^^^^
    ...<14 lines>...
        name=compartmentName,
        ^^^^^^^^^^^^^^^^^^^^^
    )
    ^
  File "C:\Users/monca/AppData/Roaming/Autodesk/ApplicationPlugins/GridfinityGenerator.bundle/Contents\lib\gridfinityUtils\binBodyGenerator.py", line 546, in createCompartment
    intersectTabFeature = targetComponent.features.combineFeatures.add(intersectTabInput)
  File "C:\Users/monca/AppData/Local/Autodesk/webdeploy/production/39e8a3d5e919c70b05ef3ebfe9c6bfc8d9ee001e/Api/Python/packages\adsk\fusion.py", line 25562, in add
    return _fusion.CombineFeatures_add(self, input)
           ~~~~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^
RuntimeError: 3 : Combine10 / Compute Failed // FEATURE_FAILED_TO_CREATE - Failed to create feature"""
ISSUE_229_ROOT = "C:/Users/monca/AppData/Roaming/Autodesk/ApplicationPlugins/GridfinityGenerator.bundle/Contents"


def test_short_trace_of_issue_229():
    assert errorReport.shortTrace(ISSUE_229_TRACE, ISSUE_229_ROOT) == r"""Traceback (most recent call last):
  File "commands/commandCreateBin/entry.py", line 1309, in generateBin
    builtBodies = binBuilder.buildBin(des, state, settings)
  File "commands/commandCreateBin/binBuilder.py", line 389, in buildBin
    binBody = createGridfinityBinBody(
  File "lib/gridfinityUtils/binBodyGenerator.py", line 214, in createGridfinityBinBody
    [compartmentMerges, compartmentCuts, compartmentHollowCuts] = createCompartment(
  File "lib/gridfinityUtils/binBodyGenerator.py", line 546, in createCompartment
    intersectTabFeature = targetComponent.features.combineFeatures.add(intersectTabInput)
RuntimeError: 3 : Combine10 / Compute Failed // FEATURE_FAILED_TO_CREATE - Failed to create feature"""


def test_short_trace_hides_paths_outside_the_add_in():
    trace = 'Traceback (most recent call last):\n  File "/Users/someone/lib/python3.12/json/decoder.py", line 3, in decode\n    x = 1\nValueError: bad'
    assert 'File "decoder.py", line 3' in errorReport.shortTrace(trace, "/elsewhere")
    assert "someone" not in errorReport.shortTrace(trace, "/elsewhere")


def test_short_trace_keeps_chained_exceptions():
    trace = "Traceback (most recent call last):\n  File \"/a/b.py\", line 1, in f\n    g()\nKeyError: 'x'\n\nDuring handling of the above exception, another exception occurred:\n\nTraceback (most recent call last):\n  File \"/a/c.py\", line 2, in h\n    f()\nValueError: y"
    short = errorReport.shortTrace(trace, "/a")
    assert "KeyError: 'x'" in short and "During handling" in short and short.endswith("ValueError: y")


def test_issue_link_opens_the_form_labelled_by_it():
    fields = _fields(_report()["issueUrl"])
    assert _report()["issueUrl"].startswith(errorReport.ISSUES_URL + "?")
    assert fields["template"] == errorReport.ISSUE_TEMPLATE
    assert "labels" not in fields


def _form(name):
    return open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".github", "ISSUE_TEMPLATE", name)).read()


def test_issue_forms_have_the_fields_the_link_fills():
    fields = [errorReport.FIELD_ERROR, errorReport.FIELD_TRACE, errorReport.FIELD_CONFIG]
    for (name, extra) in [(errorReport.ISSUE_TEMPLATE, []), (errorReport.REBUILD_ISSUE_TEMPLATE, [errorReport.FIELD_PREVIOUS_CONFIG])]:
        form = _form(name)
        for field in fields + extra:
            assert f"id: {field}\n" in form, (name, field)
    assert f"id: {errorReport.FIELD_PREVIOUS_CONFIG}\n" not in _form(errorReport.ISSUE_TEMPLATE)


def test_rebuild_opens_its_own_form():
    report = errorReport.createReport("Gridfinity bin failed", _failure(), '{"binWidth": 2.5}\n', [], '{"binWidth": 2}\n')
    assert _fields(report["issueUrl"])["template"] == errorReport.REBUILD_ISSUE_TEMPLATE


def test_rebuild_copies_the_config_from_before_that_does_not_fit():
    previous = _binConfig(labelText=_noise(4000, 2))
    report = errorReport.createReport("Gridfinity bin failed", _failure(), _binConfig(labelText=_noise(4000)), [], previousConfig=previous, defaults=_defaults())
    assert _fields(report["issueUrl"])["template"] == errorReport.REBUILD_ISSUE_TEMPLATE
    assert not report["issueClipboardIsConfig"]
    assert report["issueClipboardIsPreviousConfig"]
    assert report["issueClipboard"] == previous


def test_issue_link_has_the_whole_report_when_it_fits():
    report = _report()
    fields = _fields(report["issueUrl"])
    assert fields[errorReport.FIELD_ERROR].startswith("**Gridfinity bin failed**: `ValueError: wall too thin`")
    assert "- Add-in version: 2.2.0.0" in fields[errorReport.FIELD_ERROR]
    assert fields[errorReport.FIELD_TRACE] == report["shortTrace"]
    assert fields[errorReport.FIELD_CONFIG] == '{"generator": "bin"}'
    assert report["issueClipboard"] == report["text"]


def test_issue_link_has_the_whole_config_when_it_fits():
    config = _binConfig(binWidth=4)
    report = errorReport.createReport("Gridfinity bin failed", _failure(), config, [], defaults=_defaults())
    assert _fields(report["issueUrl"])[errorReport.FIELD_CONFIG] == config.rstrip()


def test_issue_link_has_the_changed_settings_when_the_whole_config_is_too_long():
    import json
    config = _binConfig(binWidth=4, labelText=_noise(500))
    report = errorReport.createReport("Gridfinity bin failed", _failure(), config, [["Add-in version", "2.4.2.0"]], previousConfig=_binConfig(binWidth=3, labelText=_noise(4000, 2)), defaults=_defaults())
    fields = _fields(report["issueUrl"])
    sent = json.loads(fields[errorReport.FIELD_CONFIG])
    assert sent["generator"] == "bin" and sent["generatorVersion"] == "2.4.2.0"
    assert sent["settings"] == {"binWidth": 4, "labelText": _noise(500)}
    assert not report["issueClipboardIsConfig"]


def test_issue_link_drops_the_config_from_before_first():
    report = errorReport.createReport("Gridfinity bin failed", _failure(), _binConfig(labelText=_noise(4000)), [], previousConfig=_binConfig(labelText=_noise(4000, 2)), defaults=_defaults())
    fields = _fields(report["issueUrl"])
    assert errorReport.FIELD_PREVIOUS_CONFIG not in fields
    assert _noise(4000) in fields[errorReport.FIELD_CONFIG]
    assert len(report["issueUrl"]) <= errorReport.MAX_ISSUE_URL_LENGTH


def test_issue_link_shortens_the_trace_before_packing_the_config():
    report = _report(config=_binConfig(labelText=_noise(3000)))
    report["shortTrace"] = "Traceback (most recent call last):\n" + '  File "x.py", line 1, in f\n' * 300 + "ValueError: wall too thin"
    (url, configInIssue, _) = errorReport.issueUrl(report, _defaults())
    fields = _fields(url)
    assert configInIssue and len(url) <= errorReport.MAX_ISSUE_URL_LENGTH
    assert _noise(3000) in fields[errorReport.FIELD_CONFIG]
    trace = fields[errorReport.FIELD_TRACE]
    assert trace.startswith("Traceback (most recent call last):\n...\n")
    assert trace.endswith("ValueError: wall too thin")


def test_issue_link_packs_a_config_too_long_as_text():
    # repeats, long as text but short packed, like a bin with many cells
    cells = [[x, y] for x in range(30) for y in range(30)]
    config = _binConfig(labelText="x" * 3000, binCells=cells)
    report = errorReport.createReport("Gridfinity bin failed", _failure(), config, [], defaults=_defaults())
    sent = _fields(report["issueUrl"])[errorReport.FIELD_CONFIG]
    assert sent.startswith(errorReport.PACKED_PREFIX)
    import json
    assert json.loads(errorReport.unpackConfig(sent))["settings"] == {"labelText": "x" * 3000, "binCells": cells}
    assert len(report["issueUrl"]) <= errorReport.MAX_ISSUE_URL_LENGTH
    assert not report["issueClipboardIsConfig"]


def test_issue_link_leaves_out_a_config_that_does_not_fit_and_copies_it():
    config = '{"settings": "' + _noise(9000) + '"}'
    report = _report(config=config)
    fields = _fields(report["issueUrl"])
    assert len(report["issueUrl"]) <= errorReport.MAX_ISSUE_URL_LENGTH
    assert errorReport.FIELD_CONFIG not in fields
    assert "- Add-in version: 2.2.0.0" in fields[errorReport.FIELD_ERROR]
    assert "ValueError: wall too thin" in fields[errorReport.FIELD_TRACE]
    assert report["issueClipboardIsConfig"]
    assert report["issueClipboard"] == config


def test_issue_link_keeps_the_end_of_a_long_trace():
    report = _report()
    report["shortTrace"] = "Traceback (most recent call last):\n" + '  File "x.py", line 1, in f\n' * 2000 + "ValueError: wall too thin"
    (url, _, _) = errorReport.issueUrl(report)
    trace = _fields(url)[errorReport.FIELD_TRACE]
    assert len(url) <= errorReport.MAX_ISSUE_URL_LENGTH
    assert "...\n" in trace
    assert trace.endswith("ValueError: wall too thin")


def test_pack_round_trips():
    config = '{"generator": "bin", "settings": {"labelText": "Schrauben \u00e4"}}'
    import json
    assert json.loads(errorReport.unpackConfig(errorReport.packConfig(config))) == json.loads(config)


def test_issue_title_is_prefixed():
    assert _fields(_report()["issueUrl"])["title"] == "[Error report] Gridfinity bin failed: ValueError: wall too thin"


def test_rebuild_report_has_the_config_from_before():
    report = errorReport.createReport(
        "Gridfinity bin failed",
        _failure(),
        '{"binWidth": 2.5}\n',
        [],
        '{"binWidth": 2}\n',
    )
    text = report["text"]
    assert text.index('{"binWidth": 2.5}') < text.index("<summary>Config before the rebuild</summary>") < text.index('{"binWidth": 2}')
    assert _fields(report["issueUrl"])[errorReport.FIELD_PREVIOUS_CONFIG] == '{"binWidth": 2}'


def test_new_bin_report_has_no_config_from_before():
    assert "Config before the rebuild" not in _report()["text"]
    assert errorReport.FIELD_PREVIOUS_CONFIG not in _fields(_report()["issueUrl"])
