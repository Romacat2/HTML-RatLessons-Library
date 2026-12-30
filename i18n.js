/**
 * i18n.js — простий офлайн-модуль локалізації.
 *
 * Пріоритет визначення мови:
 *   1. Мова, яку користувач уже обрав вручну раніше (localStorage).
 *   2. Системна мова Android/браузера (navigator.language).
 *   3. Фолбек (FALLBACK_LANG), якщо системна мова не підтримується.
 *
 * Словник НЕ завантажується через fetch() — на file:// (відкриття
 * сторінки подвійним кліком, без сервера) fetch до локальних файлів
 * блокується CORS-політикою браузера. Замість цього словник —
 * звичайний JS-файл, що просто присвоює об'єкт window.I18N_DICT:
 *
 *   locales.js  ->  window.I18N_DICT = {
 *     "editor.title": {
 *       uk: "Редактор уроку",
 *       en: "Lesson editor",
 *       de: "Lektion-Editor",
 *       ...
 *     },
 *     ...
 *   };
 *
 * Тобто ОДИН ключ -> об'єкт з перекладами на ВСІ мови одразу
 * (а не окремий словник на кожну мову, як було раніше). Це дозволяє
 * тримати всі 8 мов в одному locales.js і правити переклад одного
 * ключа в одному місці.
 *
 * Підключається звичайним <script> тегом до i18n.js —
 * це працює однаково на file://, на http(s):// і в Android WebView
 * (file:///android_asset/), бо браузер не накладає CORS-обмежень
 * на виконання підключеного через <script src="..."> файлу.
 *
 * Використання на сторінці:
 *   <script src="../locales.js"></script>
 *   <script src="../i18n.js"></script>
 *   ...
 *   <script>
 *     I18N.init();
 *     // applyTranslations() I18N.init() вже викликав сама
 *   </script>
 *
 * Розмітка:
 *   <h1 data-i18n="editor.title">Текст-заглушка на випадок помилки</h1>
 *   <input data-i18n-placeholder="editor.titlePlaceholder" placeholder="...">
 *
 * Динамічний текст (складається з даних + перекладу, не покривається
 * статичним data-i18n, напр. "🐀 Табличка множення" чи "✖️ Множення · Легкий"):
 * підпишіться на зміну мови через I18N.onChange(fn) і перерахуйте текст
 * у callback-у. fn викликається і одразу після setLang(), і після init()/
 * detectAndLoad(), якщо на той момент вже є підписники.
 *
 *   I18N.onChange(() => {
 *     titleEl.textContent = I18N.t(isDiv ? "x.title.div" : "x.title.mul");
 *   });
 *
 * Якщо для ключа немає перекладу поточною мовою (наприклад, додали
 * новий ключ і забули перекласти на якусь мову) — t() повертає сам
 * ключ і пише попередження в консоль. Тихого фолбеку на іншу мову
 * НЕМАЄ: так одразу видно в інтерфейсі, що переклад бракує.
 */
(function (global) {
  "use strict";

  const SUPPORTED_LANGS = ["uk", "en", "de", "fr", "es", "it", "pl", "pt"];
  const FALLBACK_LANG = "en";
  const STORAGE_KEY = "appLang";

  // Глобальна змінна, яку має виставити locales.js:
  //   window.I18N_DICT = { "key": { uk: "...", en: "...", ... }, ... }
  const DICT_GLOBAL_NAME = "I18N_DICT";

  let currentLang = FALLBACK_LANG;
  let initialized = false;
  let dictMissing = false; // true, якщо window.I18N_DICT взагалі не знайдено
  const changeListeners = [];

  /**
   * Визначає, яку мову використати при старті сторінки.
   */
  function detectInitialLang() {
    const saved = global.localStorage.getItem(STORAGE_KEY);
    if (saved && SUPPORTED_LANGS.includes(saved)) {
      return saved;
    }

    const sysLang = (global.navigator.language || "").slice(0, 2).toLowerCase();
    if (SUPPORTED_LANGS.includes(sysLang)) {
      return sysLang;
    }

    return FALLBACK_LANG;
  }

  /**
   * Встановлює поточну мову та lang-атрибут <html>.
   * Сам словник (window.I18N_DICT) при цьому ніде не копіюється —
   * t() щоразу читає з нього напряму, тож дані завжди свіжі.
   *
   * Якщо window.I18N_DICT взагалі не підключений (забули <script>
   * на сторінці, чи помилка в самому locales.js) — пишемо помилку
   * в консоль один раз і працюємо далі: t() в такому разі просто
   * повертатиме ключі замість перекладів.
   */
  function loadLang(lang) {
    if (!global[DICT_GLOBAL_NAME]) {
      if (!dictMissing) {
        console.error(
          `[i18n] Словник не знайдено (window.${DICT_GLOBAL_NAME} відсутній). Перевір, чи підключений locales.js перед i18n.js.`,
        );
        dictMissing = true;
      }
    } else {
      dictMissing = false;
    }

    currentLang = lang;
    global.document.documentElement.lang = currentLang;
  }

  /**
   * Повертає переклад за ключем для поточної мови.
   *
   * Якщо ключа немає в словнику взагалі, або немає перекладу саме
   * для currentLang — повертає сам ключ (видно в інтерфейсі, легко
   * знайти, що бракує) і пише попередження в консоль. На іншу мову
   * (напр. FALLBACK_LANG) тут НЕ перемикається навмисно.
   *
   * params дозволяє підставити значення у вигляді {n} всередині
   * рядка, напр. t("validation.needQuestion", { n: 2 }).
   */
  function t(key, params) {
    const dict = global[DICT_GLOBAL_NAME];
    const entry = dict ? dict[key] : null;

    let str;
    if (entry && Object.prototype.hasOwnProperty.call(entry, currentLang)) {
      str = entry[currentLang];
    } else {
      console.warn(
        `[i18n] Немає перекладу для ключа "${key}" (мова: "${currentLang}").`,
      );
      str = key;
    }

    if (params) {
      Object.keys(params).forEach((paramKey) => {
        str = str.replace(`{${paramKey}}`, params[paramKey]);
      });
    }
    return str;
  }

  /**
   * Проходить по всій сторінці й підставляє переклади в елементи
   * з атрибутами data-i18n / data-i18n-placeholder / data-i18n-aria-label.
   * Викликається автоматично після I18N.init(), а також варто
   * викликати повторно після динамічного рендеру нового DOM
   * (наприклад, після renderExercises() в редакторі уроку).
   */
  function applyTranslations(root) {
    const scope = root || global.document;

    scope.querySelectorAll("[data-i18n]").forEach((el) => {
      el.textContent = t(el.dataset.i18n);
    });

    scope.querySelectorAll("[data-i18n-html]").forEach((el) => {
      el.innerHTML = t(el.dataset.i18nHtml);
    });

    scope.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      el.placeholder = t(el.dataset.i18nPlaceholder);
    });
    scope.querySelectorAll("[data-i18n-aria-label]").forEach((el) => {
      el.setAttribute("aria-label", t(el.dataset.i18nAriaLabel));
    });
    scope.querySelectorAll("[data-i18n-title]").forEach((el) => {
      el.title = t(el.dataset.i18nTitle);
    });
  }

  /**
   * Підписка на зміну мови — для динамічних текстів, які неможливо
   * покрити статичним data-i18n (бо вони залежать ще й від даних:
   * вибраної операції, рівня, і т.п.). callback викликається одразу
   * після setLang(), ПІСЛЯ applyTranslations(). Повертає функцію
   * відписки (unsubscribe), на випадок якщо колись знадобиться.
   */
  function onChange(callback) {
    if (typeof callback !== "function") return () => {};
    changeListeners.push(callback);
    return () => {
      const idx = changeListeners.indexOf(callback);
      if (idx !== -1) changeListeners.splice(idx, 1);
    };
  }

  function notifyChange() {
    changeListeners.forEach((fn) => {
      try {
        fn(currentLang);
      } catch (err) {
        console.error("[i18n] Помилка в onChange-підписнику:", err);
      }
    });
  }

  /**
   * Визначає мову й готує модуль до роботи, БЕЗ застосування
   * перекладів до DOM. Призначена для виклику рано, у <head> —
   * одразу після підключення locales.js та i18n.js, до того, як
   * браузер почне будувати <body>. Це потрібно, щоб кастомні
   * елементи на зразок <app-nav> (чий connectedCallback спрацьовує
   * в момент парсингу <body>, тобто раніше за звичайний <script>
   * в кінці сторінки) бачили вже правильну currentLang через
   * I18N.getLang(), а не тимчасовий FALLBACK_LANG.
   *
   * Приклад підключення:
   *   <script src="locales.js"></script>
   *   <script src="i18n.js"></script>
   *   <script>I18N.detectAndLoad();</script>   <- ще в <head>
   *   ...
   *   <app-nav></app-nav>                       <- вже бачить правильну мову
   *   ...
   *   <script>I18N.applyTranslations();</script> <- в кінці <body>, коли DOM готовий
   */
  function detectAndLoad() {
    const lang = detectInitialLang();
    loadLang(lang);
    return currentLang;
  }

  /**
   * Повна ініціалізація сторінки: визначає мову, одразу застосовує
   * переклади до наявного DOM. Викликати в кінці <body> (чи на
   * DOMContentLoaded), коли розмітка вже є.
   *
   * Якщо на сторінці ВЖЕ викликався detectAndLoad() раніше (в <head>,
   * перед кастомними елементами на зразок <app-nav>) — init() просто
   * повторно застосує переклади, мову заново не перевизначає.
   */
  function init() {
    if (!initialized) {
      detectAndLoad();
      initialized = true;
    }
    applyTranslations();
    return currentLang;
  }

  /**
   * Змінює мову вручну (для перемикача мови в nav). Зберігає вибір
   * в localStorage - відтепер він має пріоритет над системною мовою.
   * Після застосування статичних перекладів (applyTranslations)
   * сповіщає підписників onChange(), щоб вони перерахували власні
   * динамічні тексти.
   */
  function setLang(lang) {
    if (!SUPPORTED_LANGS.includes(lang)) {
      console.error(`[i18n] Непідтримувана мова: "${lang}"`);
      return currentLang;
    }
    global.localStorage.setItem(STORAGE_KEY, lang);
    loadLang(lang);
    initialized = true;
    applyTranslations();
    notifyChange();
    return currentLang;
  }

  function getLang() {
    return currentLang;
  }

  global.I18N = {
    SUPPORTED_LANGS,
    FALLBACK_LANG,
    detectAndLoad,
    init,
    setLang,
    getLang,
    t,
    applyTranslations,
    onChange,
  };
})(window);
