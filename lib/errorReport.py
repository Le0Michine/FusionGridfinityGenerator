import base64
import json
import os
import re
import traceback
import urllib.parse
import zlib

# What a failed build shows in the error palette, see lib/ui/errorPalette.py, and the text copied from it to report
# the error. Kept free of Fusion imports so it can be unit tested

ISSUES_URL = 'https://github.com/Le0Michine/FusionGridfinityGenerator/issues/new'
# the issue forms a report opens, see .github/ISSUE_TEMPLATE, they label the issue for everyone, where labels in the
# link only work for people who can triage the repo. A bin or baseplate rebuilt in place has a form of its own with a
# box for the config it was built with before
ISSUE_TEMPLATE = 'error-report.yml'
REBUILD_ISSUE_TEMPLATE = 'rebuild-error-report.yml'
# tells reports from the add-in apart from issues opened by hand
ISSUE_TITLE_PREFIX = '[Error report]'
# GitHub turns away longer links to a new issue
MAX_ISSUE_URL_LENGTH = 8000
# the form's fields the link fills in, by their id in the form
FIELD_ERROR = 'error'
FIELD_TRACE = 'trace'
FIELD_CONFIG = 'config'
FIELD_PREVIOUS_CONFIG = 'previous-config'
# what a packed config in an issue starts with, see packConfig
PACKED_PREFIX = 'packed:'
# the fewest lines of a trace a link keeps, the last frame, its line and the error
MIN_TRACE_LINES = 3
# the add-in's folder, paths in a trace are shown from it
ADDIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# the Fusion API's own python, its frames only say the call failed, which the frame above it says too
FUSION_API_PATH = '/Api/Python/packages/adsk/'

def errorMessage(err: BaseException) -> str:
    """The last line of a traceback, the error's type and what it says"""
    return traceback.format_exception_only(type(err), err)[-1].strip()

def createReport(
    title: str,
    err: BaseException,
    config: str | None,
    environment: list[list[str]],
    previousConfig: str | None = None,
    defaults: dict | None = None,
) -> dict:
    """
    What the palette's page draws, with the report to copy. config the inputs as a config file to build
    it again, see configJson.configText, none when they couldn't be read. environment are label and value pairs, the
    versions of the add-in and Fusion and what of the design changes how things get built. previousConfig is the config
    a bin rebuilt in place was built with before, to build it as it was and rebuild it the same way. defaults are the
    settings each generator starts with, see defaultSettings.SETTINGS, the issue link only has the ones that differ
    """
    trace = ''.join(traceback.format_exception(type(err), err, err.__traceback__)).rstrip()
    report = {
        'title': title,
        'message': errorMessage(err),
        'trace': trace,
        'shortTrace': shortTrace(trace),
        'environment': environment,
        'config': config,
        'previousConfig': previousConfig,
        'issuesUrl': ISSUES_URL,
    }
    report['text'] = reportText(report)
    (report['issueUrl'], configInIssue, previousConfigInIssue) = issueUrl(report, defaults)
    # what opening the issue copies, a config to paste into the form when the link has no room for it, the one to build
    # it again first
    report['issueClipboardIsConfig'] = bool(config) and not configInIssue
    report['issueClipboardIsPreviousConfig'] = not report['issueClipboardIsConfig'] and bool(previousConfig) and not previousConfigInIssue
    report['issueClipboard'] = config if report['issueClipboardIsConfig'] else previousConfig if report['issueClipboardIsPreviousConfig'] else report['text']
    return report

def shortTrace(trace: str, root: str = ADDIN_ROOT) -> str:
    """
    The trace with what it repeats left out, paths from the add-in's folder, which also leaves out the user's name,
    and the frames in the Fusion API dropped. A frame keeps its first line of code, without the marks under it and the
    rest of a call that spans lines
    """
    root = root.replace('\\', '/').rstrip('/') + '/'
    lines = []
    inFrame = False
    keptCode = False
    skipFrame = False
    for line in trace.splitlines():
        frame = re.match(r'(\s*File ")([^"]*)(".*)', line)
        if frame:
            path = frame.group(2).replace('\\', '/')
            inFrame = True
            keptCode = False
            skipFrame = FUSION_API_PATH in path
            if skipFrame:
                continue
            if path.lower().startswith(root.lower()):
                path = path[len(root):]
            elif '/' in path:
                path = path.rsplit('/', 1)[1]
            lines.append(f'{frame.group(1)}{path}{frame.group(3)}')
            continue
        if inFrame and line.startswith('    '):
            if not skipFrame and not keptCode and not re.fullmatch(r'\s*[~^]+\s*', line):
                lines.append(line)
                keptCode = True
            continue
        inFrame = False
        skipFrame = False
        lines.append(line)
    return '\n'.join(lines)

def reportText(report: dict) -> str:
    """Markdown for a GitHub issue, the long parts fold so the issue reads well, an empty config is left out"""
    fence = '```'
    lines = [
        f'**{report["title"]}**: `{report["message"]}`',
        '',
        *environmentLines(report),
        '',
        '<details><summary>Stack trace</summary>',
        '',
        fence,
        report['shortTrace'],
        fence,
        '</details>',
    ]
    if report['config']:
        lines.extend(['', '<details><summary>Config</summary>', '', f'{fence}json', report['config'].rstrip(), fence, '</details>'])
    if report['previousConfig']:
        lines.extend(['', '<details><summary>Config before the rebuild</summary>', '', f'{fence}json', report['previousConfig'].rstrip(), fence, '</details>'])
    return '\n'.join(lines) + '\n'

def environmentLines(report: dict) -> list[str]:
    return [f'- {label}: {value}' for (label, value) in report['environment']]

def changedConfig(config: str | None, defaults: dict | None, indent: int | None = 4) -> str | None:
    """
    The config with only the settings that differ from the defaults of its generator, like a test case has them, see
    commandSnapshotTests/testCases.py. None when it can't tell, a config it can't read or a generator without defaults
    """
    try:
        data = json.loads(config or '')
        generatorDefaults = (defaults or {})[data['generator']]
        settings = data['settings']
    except (ValueError, KeyError, TypeError):
        return None
    # the defaults as a config has them, lists for tuples
    generatorDefaults = json.loads(json.dumps(generatorDefaults))
    changed = {name: value for (name, value) in settings.items() if name not in generatorDefaults or value != generatorDefaults[name]}
    return json.dumps({**data, 'settings': changed}, indent=indent, ensure_ascii=False, separators=None if indent else (',', ':'))

def packConfig(config: str) -> str:
    """The config compressed for a link it doesn't fit as text, see unpackConfig"""
    try:
        config = json.dumps(json.loads(config), ensure_ascii=False, separators=(',', ':'))
    except ValueError:
        pass
    return PACKED_PREFIX + base64.urlsafe_b64encode(zlib.compress(config.encode('utf-8'), 9)).decode('ascii').rstrip('=')

def unpackConfig(packed: str) -> str:
    """The config of a packed one from an issue, packConfig"""
    data = packed.strip().removeprefix(PACKED_PREFIX)
    return zlib.decompress(base64.urlsafe_b64decode(data + '=' * (-len(data) % 4))).decode('utf-8')

def shortenedTraces(trace: str) -> list[str]:
    """The trace with fewer and fewer of its lines, from the middle, its start says what failed and its end where"""
    lines = trace.splitlines()
    if len(lines) <= MIN_TRACE_LINES + 1:
        return [trace]
    return [trace] + ['\n'.join([lines[0], '...', *lines[-keep:]]) for keep in range(len(lines) - 2, MIN_TRACE_LINES - 1, -1)]

def issueTemplate(report: dict) -> str:
    """The form for the report, the one for a rebuild when there's a config from before"""
    return REBUILD_ISSUE_TEMPLATE if report['previousConfig'] else ISSUE_TEMPLATE

def issueUrl(report: dict, defaults: dict | None = None) -> tuple[str, bool, bool]:
    """
    A new issue from the form with the report filled in, and whether the link has the config and the config from before
    a rebuild. What doesn't fit the link
    goes in turns: the whole configs for the settings changed from the defaults, the config from before a rebuild, the
    middle of the trace, the config as text for a packed one, and last the config
    """
    title = f'{ISSUE_TITLE_PREFIX} {report["title"]}: {report["message"]}'
    error = '\n'.join([f'**{report["title"]}**: `{report["message"]}`', '', *environmentLines(report)])
    def url(config: str, previousConfig: str, trace: str) -> str:
        fields = {'template': issueTemplate(report), 'title': title, FIELD_ERROR: error, FIELD_TRACE: trace}
        if config:
            fields[FIELD_CONFIG] = config.rstrip()
        if previousConfig:
            fields[FIELD_PREVIOUS_CONFIG] = previousConfig.rstrip()
        return f'{ISSUES_URL}?{urllib.parse.urlencode(fields)}'
    def fits(link: str) -> bool:
        return len(link) <= MAX_ISSUE_URL_LENGTH

    config = report['config'] or ''
    previousConfig = report['previousConfig'] or ''
    trace = report['shortTrace']
    changed = changedConfig(config, defaults) or config
    changedPrevious = changedConfig(previousConfig, defaults) or previousConfig
    for link in [url(config, previousConfig, trace), url(changed, changedPrevious, trace), url(changed, '', trace)]:
        if fits(link):
            return (link, bool(config), bool(previousConfig) and FIELD_PREVIOUS_CONFIG + '=' in link)
    traces = shortenedTraces(trace)
    def shortest(config: str) -> str | None:
        """The link with the most of the trace that fits with the config, none when even the shortest trace doesn't"""
        if not fits(url(config, '', traces[-1])):
            return None
        (fitting, tooLong) = (len(traces) - 1, -1)
        # the links get shorter with each trace, the first that fits is found halving the ones left
        while fitting - tooLong > 1:
            middle = (fitting + tooLong) // 2
            if fits(url(config, '', traces[middle])):
                fitting = middle
            else:
                tooLong = middle
        return url(config, '', traces[fitting])
    if config:
        configs = [changed, changedConfig(config, defaults, indent=None) or changed, packConfig(changedConfig(config, defaults, indent=None) or config)]
        for candidate in dict.fromkeys(configs):
            link = shortest(candidate)
            if link is not None:
                return (link, True, False)
    return (shortest('') or url('', '', ''), False, False)
