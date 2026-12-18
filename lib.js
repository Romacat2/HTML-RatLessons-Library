// Спільна логіка бібліотеки уроків (lessons/ і spelling/).
// Дублює невелику частину LessonsStore з основного застосунку
// (encodeLessonForUrl, isImage) навмисно — бібліотека є окремим
// репозиторієм і не повинна залежати від коду іншого репо.

const LibraryShared = (() => {
  // ---- Dev-режим для скріншотів ------------------------------------
  // Вмикається командою в консолі браузера: LibraryShared.enableDevPreview()
  // Діє лише до перезавантаження сторінки (живе в пам'яті, не в
  // localStorage) — саме так, як і задумано для одноразової зйомки
  // скріншотів. Коли увімкнено, папки в сітці не показуються як
  // іконки 📁: замість кожної папки рендериться картка ОДНОГО
  // випадкового уроку з неї (шукаємо рекурсивно вглиб, якщо в
  // папці самі лише підпапки), а клік по картці одразу відкриває
  // цей урок, а не заходить всередину папки.
  let devPreviewEnabled = false;

  function enableDevPreview() {
    devPreviewEnabled = true;
    console.log(
      "[LibraryShared] Dev-режим прев'ю увімкнено до перезавантаження сторінки. " +
        "Папки тепер показують випадковий урок замість себе.",
    );
    document.dispatchEvent(new Event("library:devpreview-changed"));
  }

  function disableDevPreview() {
    devPreviewEnabled = false;
    console.log("[LibraryShared] Dev-режим прев'ю вимкнено.");
    document.dispatchEvent(new Event("library:devpreview-changed"));
  }

  function isDevPreviewEnabled() {
    return devPreviewEnabled;
  }

  // Повний менеджер навігації по папках бібліотеки.
  // rootBaseDir — спільний корінь без мови ("data").
  // Інші опції ті самі, що й у renderLibraryGrid (gridEl, emptyEl,
  // renderPreview, onError), плюс опційний backBtnEl/backLabelEl,
  // якщо хочеш оновлювати текст кнопки "Назад" при заглибленні.
  function initLibraryBrowser({
    rootBaseDir,
    gridEl,
    emptyEl,
    renderPreview,
    onError,
    onOpenLesson,
  }) {
    function getPathFromUrl() {
      const params = new URLSearchParams(location.search);
      const raw = params.get("path") || "";
      return raw ? raw.split("/").filter(Boolean) : [];
    }

    function buildDirPath(segments) {
      const lang = window.I18N ? window.I18N.getLang() : "uk";
      return [rootBaseDir, lang, ...segments].map(encodeURIComponent).join("/");
      // якщо твої назви папок зберігаються як є (з кирилицею/емодзі)
      // у реальних іменах директорій на диску, а fetch() сам
      // енкодить URL — залиш encodeURIComponent; якщо файли сервер
      // віддає по "сирих" байтах шляху без енкоду, прибери його тут.
    }

    async function renderCurrent() {
      const segments = getPathFromUrl();
      const dirPath = buildDirPath(segments);
      await renderLibraryGrid({
        dirPath,
        gridEl,
        emptyEl,
        renderPreview,
        onError,
        devPreview: devPreviewEnabled,
        onOpenFolder: (folderName) => {
          const next = [...segments, folderName];
          const url = `${location.pathname}?path=${encodeURIComponent(next.join("/"))}`;
          history.pushState({ path: next }, "", url);
          renderCurrent();
        },
        onOpenLesson,
      });
      document.dispatchEvent(new Event("library:pathchange"));
    }

    window.addEventListener("popstate", renderCurrent);
    // Якщо dev-режим вмикають/вимикають консоллю вже після першого
    // рендеру — перемальовуємо поточну сторінку, щоб ефект був видно
    // одразу, без ручного F5 (хоча сам дебаг-флаг і так не переживе F5).
    document.addEventListener("library:devpreview-changed", renderCurrent);

    return { renderCurrent, getPathFromUrl };
  }

  function isInApp() {
    return typeof window.AndroidNav !== "undefined";
  }

  function setupBackButton(
    selector,
    backToAppKey,
    getPathSegments,
    goUp,
    backToRootKey,
  ) {
    const btn = document.querySelector(selector);
    if (!btn) return;

    const originalText = btn.textContent;
    const originalHref = btn.getAttribute("href");

    function refresh() {
      const segments = getPathSegments ? getPathSegments() : [];
      if (segments.length > 0) {
        const parentLabel =
          segments.length > 1
            ? segments[segments.length - 2]
            : tr(backToRootKey);
        btn.textContent = `← ${parentLabel}`;
        btn.onclick = (e) => {
          e.preventDefault();
          goUp();
        };
      } else if (isInApp()) {
        btn.textContent = tr(backToAppKey);
        btn.onclick = (e) => {
          e.preventDefault();
          window.AndroidNav.goBack();
        };
      } else {
        // Корінь, поза апкою: повертаємо початковий стан кнопки з HTML
        btn.textContent = originalText;
        btn.onclick = null;
        if (originalHref) btn.setAttribute("href", originalHref);
      }
    }

    refresh();
    window.addEventListener("popstate", refresh);
    document.addEventListener("library:pathchange", refresh);
    return refresh;
  }

  function isImage(value) {
    return typeof value === "string" && /^https?:\/\//i.test(value.trim());
  }

  function tr(key, params) {
    // i18n.js може бути не підключений на якихось сторінках —
    // тоді просто показуємо сам ключ, аби не впасти з помилкою.
    return window.I18N ? window.I18N.t(key, params) : key;
  }

  function base64UrlEncode(bytes) {
    let binary = "";
    bytes.forEach((b) => (binary += String.fromCharCode(b)));
    return btoa(binary)
      .replace(/\+/g, "-")
      .replace(/\//g, "_")
      .replace(/=+$/, "");
  }

  async function encodeLessonForUrl(lessonWithType) {
    const json = JSON.stringify(lessonWithType);
    const bytes = new TextEncoder().encode(json);
    if (typeof CompressionStream === "function") {
      try {
        const stream = new Blob([bytes])
          .stream()
          .pipeThrough(new CompressionStream("gzip"));
        const compressed = await new Response(stream).arrayBuffer();
        return base64UrlEncode(new Uint8Array(compressed));
      } catch {
        // якщо стиснення чомусь не вдалось - падаємо на нестиснутий варіант нижче
      }
    }
    return base64UrlEncode(bytes);
  }

  // Детермінований вибір прев'ю-картинки уроку: перша вправа з
  // question-URL картинки (lessons), або null для spelling (там
  // картинок немає за дизайном - картка показує олівець-заглушку).
  function pickPreviewImage(lesson) {
    if (!Array.isArray(lesson.exercises)) return null;
    const withImage = lesson.exercises.find((ex) => isImage(ex.question));
    return withImage ? withImage.question : null;
  }

  function slugifyTitle(title) {
    return (
      (title || "bez-nazvy")
        .toLowerCase()
        .replace(/[^a-zа-яіїєґ0-9]+/giu, "-")
        .replace(/^-+|-+$/g, "") || "bez-nazvy"
    );
  }

  function showToast(message) {
    let toast = document.querySelector(".library-toast");
    if (!toast) {
      toast = document.createElement("div");
      toast.className = "library-toast";
      document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.classList.add("show");
    clearTimeout(toast._hideTimer);
    toast._hideTimer = setTimeout(() => toast.classList.remove("show"), 2200);
  }

  // Мовна тека: baseDir — спільний корінь ("data"), фактичні
  // уроки лежать в baseDir/<lang>/. Мова береться з I18N.getLang(),
  // якщо i18n.js підключений; інакше — фолбек "uk" (стара поведінка).
  function resolveDataDir(baseDir) {
    const lang = window.I18N ? window.I18N.getLang() : "uk";
    return `${baseDir}/${lang}`;
  }

  function isFolderEntry(name) {
    return !/\.(json|html)$/i.test(name);
  }

  // Завантажує manifest.json поточної директорії і ділить вміст
  // на уроки (файли) та підпапки (записи без розширення).
  // Повертає { lessons: [...], folders: [...] } — folders це просто
  // масив рядків-назв (вони ж імена директорій + відображувані назви).
  async function loadLessons(dirPath) {
    const manifestRes = await fetch(`${dirPath}/manifest.json`);
    if (!manifestRes.ok) {
      throw new Error(
        `Не вдалося завантажити manifest.json (${manifestRes.status})`,
      );
    }
    const entries = await manifestRes.json();

    const fileNames = entries.filter((name) => !isFolderEntry(name));
    const folders = entries.filter(isFolderEntry);

    const lessons = await Promise.all(
      fileNames.map(async (name) => {
        try {
          const res = await fetch(`${dirPath}/${name}`);
          if (!res.ok) return null;
          const data = await res.json();
          data.__file = name;
          return data;
        } catch {
          return null;
        }
      }),
    );
    return { lessons: lessons.filter(Boolean), folders };
  }

  // Для dev-прев'ю: заходить у папку folderName (відносно dirPath) і
  // намагається знайти там один випадковий урок. Якщо в папці є
  // уроки — обирає випадковий з них. Якщо уроків немає, а є лише
  // підпапки — занурюється в випадкову підпапку (рекурсивно, з
  // обмеженням глибини, щоб не зациклитись на порожній гілці).
  // Повертає { lesson, path } або null, якщо нічого знайти не вдалось
  // (наприклад, папка порожня на всіх рівнях).
  async function pickRandomLessonFromFolder(dirPath, folderName, depth = 0) {
    if (depth > 6) return null; // запобіжник від аномально глибокої/кільцевої структури
    const childPath = `${dirPath}/${encodeURIComponent(folderName)}`;
    let entries;
    try {
      entries = await loadLessons(childPath);
    } catch {
      return null;
    }
    if (entries.lessons.length > 0) {
      const lesson =
        entries.lessons[Math.floor(Math.random() * entries.lessons.length)];
      return { lesson, path: childPath };
    }
    if (entries.folders.length > 0) {
      const shuffled = [...entries.folders].sort(() => Math.random() - 0.5);
      for (const nextFolder of shuffled) {
        const found = await pickRandomLessonFromFolder(
          childPath,
          nextFolder,
          depth + 1,
        );
        if (found) return found;
      }
    }
    return null;
  }

  // Перемальовує сітку карток уроків у gridEl для поточної мови.
  // Викликається і при першому завантаженні сторінки, і повторно —
  // щоразу, коли I18N.onChange() повідомляє про зміну мови.
  //
  // baseDir — спільний корінь даних ("data"), саме той, що й
  // передається в loadLessons(). renderPreview(lesson) повертає
  // innerHTML прев'ю-блоку картки (своя для lessons/ і spelling/).
  //
  // devPreview: якщо true (вмикається LibraryShared.enableDevPreview()
  // в консолі, діє до перезавантаження сторінки) — кожна папка
  // замінюється карткою одного випадкового уроку з неї, і клік по
  // такій картці одразу відкриває урок (через onOpenLesson), а не
  // заходить у папку. Призначено для зйомки скріншотів бібліотеки,
  // коли треба відразу бачити живий контент, а не список іконок 📁.
  //
  // onOpenLesson(lesson): викликається при кліку на картку
  // dev-прев'ю замість звичної навігації в папку. Якщо не передано —
  // dev-картка просто веде себе як звичайна картка уроку (показує
  // кнопки "поділитись"/"завантажити", нікуди не "заходить").
  //
  // Повертає проміс, який виконується після завершення перемальовки
  // (зручно, якщо виклику потрібно знати, що рендер закінчився).
  async function renderLibraryGrid({
    dirPath,
    gridEl,
    emptyEl,
    renderPreview,
    onError,
    onOpenFolder,
    devPreview = false,
    onOpenLesson,
  }) {
    gridEl.innerHTML = "";
    emptyEl.style.display = "none";

    try {
      const { lessons, folders } = await loadLessons(dirPath);
      if (lessons.length === 0 && folders.length === 0) {
        emptyEl.style.display = "block";
        return;
      }

      if (devPreview && folders.length > 0) {
        // Dev-режим: замість карток-папок одразу показуємо випадковий
        // урок із кожної. Запити йдуть паралельно — для зйомки
        // скріншотів швидкість важливіша за ощадливість запитів.
        const previews = await Promise.all(
          folders.map((folderName) =>
            pickRandomLessonFromFolder(dirPath, folderName),
          ),
        );
        folders.forEach((folderName, i) => {
          const found = previews[i];
          if (found) {
            gridEl.appendChild(
              renderLessonCard(found.lesson, renderPreview, {
                devBadgeLabel: folderName,
                onClick: onOpenLesson
                  ? () => onOpenLesson(found.lesson)
                  : undefined,
              }),
            );
          } else {
            // Порожня папка навіть у dev-режимі — показуємо її як є,
            // щоб не ховати мовчки проблему з даними.
            gridEl.appendChild(renderFolderCard(folderName, onOpenFolder));
          }
        });
      } else {
        folders.forEach((folderName) => {
          gridEl.appendChild(renderFolderCard(folderName, onOpenFolder));
        });
      }

      lessons.forEach((lesson) => {
        gridEl.appendChild(renderLessonCard(lesson, renderPreview));
      });
    } catch (err) {
      console.warn("Не вдалося завантажити бібліотеку уроків:", err);
      if (typeof onError === "function") {
        onError(err);
      } else {
        emptyEl.textContent = tr("library.lessons.loadError");
        emptyEl.style.display = "block";
      }
    }
  }

  // Підписує сторінку на зміну мови: при I18N.onChange() перемальовує
  // сітку карток заново з мовної теки нового I18N.getLang(). Викликати
  // один раз на сторінці, одразу після першого renderLibraryGrid().
  // Повертає функцію відписки від I18N.onChange (може знадобитись,
  // хоча на цих сторінках сторінка просто живе, поки підписка жива).
  function watchLanguageChanges(options) {
    if (!window.I18N) return () => {};
    return window.I18N.onChange(() => {
      renderLibraryGrid(options);
    });
  }

  // Будує одну картку уроку. renderPreview(lesson) повертає innerHTML
  // прев'ю-блоку (картинка або заглушка) — різне для lessons/spelling.
  //
  // extra.devBadgeLabel: якщо задано — на картці малюється невеликий
  // бейдж з назвою папки, з якої взято цей випадковий урок (корисно
  // під час самої зйомки скрінів, щоб бачити що є що; на звичайному
  // скріншоті для Google Play цей бейдж можна приховати/прибрати
  // через CSS .lesson-card-dev-badge, якщо він буде заважати).
  // extra.onClick: якщо задано — клік по картці (поза кнопками дій)
  // викликає цей колбек замість звичної поведінки картки уроку.
  function renderLessonCard(lesson, renderPreview, extra = {}) {
    const { devBadgeLabel, onClick } = extra;
    const card = document.createElement("div");
    card.className = "lesson-card";

    const previewHtml = renderPreview(lesson);
    const fileName = `lesson-${slugifyTitle(lesson.title)}.json`;

    card.innerHTML = `
      ${devBadgeLabel ? `<div class="lesson-card-dev-badge">📁 ${escapeHtml(devBadgeLabel)}</div>` : ""}
      ${previewHtml}
      <div class="lesson-card-body">
        <div class="lesson-card-title">${escapeHtml(lesson.title || tr("library.card.untitled"))}</div>
        <div class="lesson-card-actions">
          <a href="#" class="csharp-btn" style="background:#4caf50" data-action="link">🔗 ${tr("library.card.asLink")}</a>
          <a href="#" class="csharp-btn" style="background:#607d8b" data-action="file">${tr("library.card.asFile")}</a>
        </div>
      </div>
    `;

    card
      .querySelector('[data-action="file"]')
      .addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        downloadLessonFile(lesson, fileName);
      });

    card
      .querySelector('[data-action="link"]')
      .addEventListener("click", async (e) => {
        e.preventDefault();
        e.stopPropagation();
        await shareLessonLink(lesson);
      });

    if (onClick) {
      card.classList.add("lesson-card-clickable");
      card.addEventListener("click", onClick);
    }

    return card;
  }

  function renderFolderCard(folderName, onOpenFolder) {
    const card = document.createElement("div");
    card.className = "lesson-card folder-card";
    card.innerHTML = `
      <div class="lesson-card-preview-fallback">📁</div>
      <div class="lesson-card-body">
        <div class="lesson-card-title">${escapeHtml(folderName)}</div>
      </div>
    `;
    card.addEventListener("click", () => onOpenFolder(folderName));
    return card;
  }

  function downloadLessonFile(lesson, fileName) {
    const { __file, ...clean } = lesson;
    const json = JSON.stringify(clean, null, 2);
    const blob = new Blob([json], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = fileName;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function shareLessonLink(lesson) {
    const { __file, id, ...rest } = lesson;
    const encoded = await encodeLessonForUrl(rest);
    const shareUrl = `ratlessons://import?data=${encoded}`;

    const link = document.createElement("a");
    link.href = shareUrl;
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    link.remove();

    setTimeout(() => {
      showShareFallback(shareUrl, lesson.title);
    }, 700);
  }

  function showShareFallback(shareUrl, title) {
    const box = document.createElement("div");
    box.className = "share-link-box";
    box.innerHTML = `
          <p class="share-link-hint">${tr("library.card.shareFallbackHint")}</p>
          <div class="share-link-text">${escapeHtml(shareUrl)}</div>
          <div class="lesson-card-actions">
              <a href="#" class="csharp-btn" style="background:#4caf50" id="fallbackCopyBtn">${tr("library.card.copy")}</a>
              ${navigator.share ? `<a href="#" class="csharp-btn" style="background:#009688" id="fallbackShareBtn">${tr("library.card.share")}</a>` : ""}
          </div>
      `;
    document.body.appendChild(box);

    box
      .querySelector("#fallbackCopyBtn")
      .addEventListener("click", async (e) => {
        e.preventDefault();
        try {
          await navigator.clipboard.writeText(shareUrl);
          showToast(tr("library.card.linkCopied"));
        } catch {
          prompt(tr("library.card.copyManually"), shareUrl);
        }
        box.remove();
      });

    const shareBtn = box.querySelector("#fallbackShareBtn");
    if (shareBtn) {
      shareBtn.addEventListener("click", async (e) => {
        e.preventDefault();
        try {
          await navigator.share({ title, url: shareUrl });
        } catch {}
        box.remove();
      });
    }

    setTimeout(() => box.remove(), 8000);
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str || "";
    return div.innerHTML;
  }

  return {
    isImage,
    pickPreviewImage,
    loadLessons,
    renderLessonCard,
    renderFolderCard,
    renderLibraryGrid,
    watchLanguageChanges,
    initLibraryBrowser,
    showToast,
    escapeHtml,
    isInApp,
    setupBackButton,
    enableDevPreview,
    disableDevPreview,
    isDevPreviewEnabled,
  };
})();
