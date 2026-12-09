"""
Translations of the texts the add-in shows. The code refers to a text by its key, like bin.main_dimensions, t() gives it
in the language of LANGUAGE. The texts are in lib/translations, one file per language: en.py has every key, the
other languages only what they translate, a key a language lacks shows in English.

Only what is shown is translated: dialog labels, tooltips, messages, and the names of sketches and construction
planes (see sketchName). Other names that end up in the design (bodies, timeline features, parameters, the settings
kept in a body's tag) and config files stay English, the add-in finds them again by those names. These English
names also show up as values, e.g. a dropdown item: value() translates one by its English text, item() and key()
show dropdown items translated and read them back in English.

The pages of the dialogs have their own dictionaries, see lib/ui/html/translations
"""

import glob
import importlib.util
import os

# a language of TRANSLATIONS or 'en' English, 'auto' the one Fusion is set to, see FUSION_LANGUAGES, English when it has none
LANGUAGE = 'auto'

# Fusion's languages, by their name in adsk.core.UserLanguages, that have a translation
FUSION_LANGUAGES = {
    'GermanLanguage': 'de',
}


def _loadTranslations() -> dict[str, dict[str, str]]:
    """The texts of every language file in lib/translations, by language code"""
    translations: dict[str, dict[str, str]] = {}
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'translations')
    for path in sorted(glob.glob(os.path.join(folder, '*.py'))):
        code = os.path.splitext(os.path.basename(path))[0]
        spec = importlib.util.spec_from_file_location(f'gridfinityTranslations_{code}', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        translations[code] = module.TEXTS
    return translations


# the translations by language code, texts by their key
TRANSLATIONS: dict[str, dict[str, str]] = _loadTranslations()

_language: str | None = None
# shown text to the English one, for dropdown items and labels kept in English, see key()
_reverse: dict[str, str] = {}
# English text to its key, see value()
_keys: dict[str, str] = {}


def language() -> str:
    global _language
    if _language is None:
        _language = LANGUAGE
        if LANGUAGE == 'auto':
            try:
                # imported here, the modules kept free of Fusion for their tests import this one too
                import adsk.core
                userLanguage = adsk.core.Application.get().preferences.generalPreferences.userLanguage
                _language = next((code for (name, code) in FUSION_LANGUAGES.items() if userLanguage == getattr(adsk.core.UserLanguages, name, None)), 'en')
            except Exception:
                _language = 'en'
    return _language


def t(textKey: str, **values) -> str:
    """The text of a key in the add-in's language, {name} placeholders are filled from values. A key without
    a text shows as it is"""
    english = TRANSLATIONS['en'].get(textKey, textKey)
    shown = TRANSLATIONS.get(language(), {}).get(textKey, english)
    if shown != english:
        _reverse.setdefault(shown, english)
    return shown.format(**values) if values else shown


def value(english: str, **values) -> str:
    """The text for an English one the add-in got as data, like a name kept in a body's tag or a dropdown value,
    as t() gives it. An English text without a key stays as it is"""
    if not _keys:
        _keys.update({text: textKey for (textKey, text) in TRANSLATIONS['en'].items()})
    return t(_keys.get(english, english), **values) if english in _keys else (english.format(**values) if values else english)


def pageQuery() -> str:
    """The query that tells a page its language, see lib/ui/html/i18n.js, none for English"""
    return f'?lang={language()}' if language() != 'en' else ''


def item(name: str) -> str:
    """A dropdown item as shown, key() gives its English name back"""
    shown = value(name)
    _reverse[shown] = name
    return shown


def key(shown: str) -> str:
    """The English text of a translated one, for dropdown items and labels the add-in keeps in English"""
    return _reverse.get(shown, shown)


def sketchName(name: str) -> str:
    """Foot sketch shows as Skizze Fuß. Sketches and construction planes are only named for the browser,
    the add-in doesn't look them up by name, so unlike bodies and features they can be translated"""
    return _partName(name, ' sketch', 0)


def planeName(name: str) -> str:
    """Compartment 2 cavity plane shows as Ebene Fach 2, Hohlraum, see sketchName"""
    return _partName(name, ' plane', 1)


def _partName(name: str, suffix: str, kind: int) -> str:
    """The name of a sketch or plane, kind 0 or 1, from the pieces of the language, see PARTS"""
    if language() not in PARTS:
        return name
    base = name[:-len(suffix)] if name.endswith(suffix) else name
    return f'{PARTS[language()][kind]} {partText(base)}'


def partText(text: str) -> str:
    """The generated names are built from the pieces of PARTS, in German those of PARTS_DE, e.g. Lip cutout groove layer 1, the pieces are
    translated one by one, longest first, and joined with commas: Stapelrand-Ausschnitt, Rille Lage 1.
    Numbers and single axis letters stay with the piece before them, unknown words stay English"""
    words = text.split(' ')
    pieces: list[str] = []
    index = 0
    while index < len(words):
        for end in range(len(words), index, -1):
            phrase = ' '.join(words[index:end]).lower()
            if phrase in PARTS[language()][2]:
                pieces.append(PARTS[language()][2][phrase])
                index = end
                break
        else:
            # numbers, axis letters and unknown words go with the piece before them
            if pieces:
                pieces[-1] += f' {words[index]}'
            else:
                pieces.append(words[index])
            index += 1
    shown = ', '.join(pieces)
    return shown[:1].upper() + shown[1:]


# pieces of the sketch and plane names, lower case
PARTS_DE: dict[str, str] = {
    # bin
    'bin body': 'Boxkörper',
    'foot': 'Fuß',
    'joint origin': 'Gelenkursprung',
    'lip body': 'Stapelrand',
    'lip cutout': 'Stapelrand-Ausschnitt',
    'lip middle cutout': 'Stapelrand-Ausschnitt Mitte',
    'lip top chamfer': 'Stapelrand-Fase oben',
    'lip bottom chamfer': 'Stapelrand-Fase unten',
    'lip notch': 'Stapelrand-Kerbe',
    'lip support': 'Stapelrand-Stütze',
    'lip support inside': 'Stapelrand-Stütze innen',
    'box': 'Quader',
    'cone': 'Kegel',
    'compartment': 'Fach',
    'compartments top clearance': 'Fächer, Freiraum oben',
    'cavity': 'Hohlraum',
    'recess': 'Aussparung',
    'label tab': 'Beschriftungslasche',
    'label': 'Beschriftung',
    'hollow': 'Aushöhlung',
    'icon': 'Symbol',
    'text': 'Text',
    'front': 'vorne',
    'back opening': 'Öffnung hinten',
    'min x corner opening': 'Ecköffnung min. X',
    'max x corner opening': 'Ecköffnung max. X',
    'min x side opening': 'Seitenöffnung min. X',
    'max x side opening': 'Seitenöffnung max. X',
    'outer clearance trim': 'Außenspiel-Beschnitt',
    'shell interior': 'Schale innen',
    'wall junction pocket': 'Wandecken-Tasche',
    'wall crease': 'Wandfalz',
    'wall crease inside': 'Wandfalz innen',
    'profile': 'Profil',
    'panel': 'Feld',
    # feet and sockets
    'xz mid': 'Mitte XZ',
    'yz mid': 'Mitte YZ',
    'groove': 'Rille',
    'groove layer': 'Rille Lage',
    'magnet socket': 'Magnetaufnahme',
    'magnet tab': 'Klemmnase',
    'screw hole': 'Schraubloch',
    'screw head': 'Schraubenkopf',
    'half width': 'halbe Breite',
    'half length': 'halbe Länge',
    'half corner': 'halbe Ecke',
    # baseplate
    'plate': 'Platte',
    'socket': 'Aufnahme',
    'socket cell': 'Aufnahmezelle',
    'cell': 'Zelle',
    'skeleton cutout': 'Skelett-Ausschnitt',
    'connection hole': 'Verbindungsloch',
    'outline trim': 'Umriss-Beschnitt',
    'pieces cut': 'Teile-Schnitt',
    'padding left': 'Rand links',
    'padding right': 'Rand rechts',
    'padding top': 'Rand oben',
    'padding bottom': 'Rand unten',
}


# the words for sketch and plane put before the names of sketches and planes, and the pieces of the names
PARTS: dict[str, tuple[str, str, dict[str, str]]] = {
    'de': ('Skizze', 'Ebene', PARTS_DE),
}
