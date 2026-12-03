// Translates the texts of the pages, as lib/i18n.py does for the dialogs. A text is found by its key: elements with
// data-i18n (their text), data-i18n-title and data-i18n-placeholder are filled when the page is loaded, texts a page
// builds from values come from i18n.t(key, values). The English text in the markup is only what shows when this
// script fails. The texts are in translations/<language>.js, English has every key, another language the ones it
// translates and shows the rest in English.
const i18n = (() => {
    // the language lib/i18n.py chose, the add-in puts it in the page's address, see pageQuery there
    const LANGUAGE = new URLSearchParams(window.location.search).get('lang') || 'en';

    // the files are written into the page here, so they are loaded before the scripts that follow this one
    const base = document.currentScript.src.replace(/[^/]*$/, '');
    for (const language of LANGUAGE === 'en' ? ['en'] : ['en', LANGUAGE]) {
        document.write(`<script src="${base}translations/${language}.js"><\/script>`);
    }

    const ATTRIBUTES = ['title', 'placeholder'];

    function texts(language) {
        return (window.i18nTexts && window.i18nTexts[language]) || {};
    }

    // English text to its key, see value()
    let keys = null;

    function t(key, values) {
        let text = texts(LANGUAGE)[key];
        if (text === undefined) {
            text = texts('en')[key];
        }
        if (text === undefined) {
            return key;
        }
        return values ? text.replace(/\{(\w+)\}/g, (match, name) => (name in values ? values[name] : match)) : text;
    }

    // the text for an English one the page got as data, like the name of a label icon, as t() gives it. An English
    // text without a key stays as it is
    function value(english) {
        if (keys === null) {
            keys = {};
            for (const [key, text] of Object.entries(texts('en'))) {
                keys[text] = key;
            }
        }
        return Object.prototype.hasOwnProperty.call(keys, english) ? t(keys[english]) : english;
    }

    function translateElement(element) {
        const key = element.dataset.i18n;
        if (key !== undefined) {
            element.textContent = t(key);
        }
        for (const name of ATTRIBUTES) {
            const attributeKey = element.getAttribute(`data-i18n-${name}`);
            if (attributeKey !== null) {
                element.setAttribute(name, t(attributeKey));
            }
        }
    }

    function start() {
        document.querySelectorAll('[data-i18n], [data-i18n-title], [data-i18n-placeholder]').forEach(translateElement);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', start);
    } else {
        start();
    }
    return { t, value, language: LANGUAGE };
})();
