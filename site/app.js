(function () {
  "use strict";

  const REPO = "thinh1234-cyber/PassGuard-Prototype";
  const RELEASE_API = `https://api.github.com/repos/${REPO}/releases/latest`;
  const FALLBACK_RELEASE_URL = `https://github.com/${REPO}/releases/latest`;

  const I18N = {
    en: {
      "nav.features": "Features",
      "nav.sync": "Wi-Fi Sync",
      "nav.privacy": "Privacy",
      "chips.encrypted": "Local vault",
      "chips.noCloud": "No cloud",
      "diagram.pc": "Windows PC",
      "diagram.android": "Android Phone",
      "diagram.channel": "Encrypted LAN · QR + PIN",
      "hero.title": "Your passwords stay on your devices.",
      "hero.lead":
        "A clean, offline-first password manager for Windows and Android. No cloud account, no subscription — just an encrypted local vault that syncs straight over your Wi-Fi.",
      "hero.winBtn": "Download for Windows",
      "hero.apkBtn": "Download for Android",
      "hero.checksums": "SHA-256 checksums",
      "hero.allReleases": "All releases",
      "hero.source": "Source code",
      "preview.title": "Wi-Fi Sync",
      "preview.status": "Local only",
      "preview.caption":
        "Scan this QR to open PassGuard on your phone — or pair two devices over the same Wi-Fi.",
      "preview.pinLabel": "One-time PIN",
      "preview.pinCopied": "Copied",
      "features.title": "Built for everyday speed and peace of mind",
      "features.subtitle":
        "Everything stays focused on managing, finding, and syncing accounts without clutter.",
      "features.f1.title": "Offline-first vault",
      "features.f1.body":
        "Your accounts live in a single encrypted file on your device. Unlock quickly with a local PIN while keeping your Master Password required for backups.",
      "features.f2.title": "Direct Wi-Fi sync",
      "features.f2.body":
        "Move updates straight between PC and Android on the same network. Pull or send with QR pairing and a one-time 6-digit PIN.",
      "features.f3.title": "Smart merge",
      "features.f3.body":
        "Merge vaults instead of overwriting them. Preview added, updated, and kept entries before applying changes — including one-click merge when both share the same password.",
      "features.f4.title": "Groups, icons, and fast updates",
      "features.f4.body":
        "Organize platforms into custom groups with built-in icons (including popular Vietnamese services), recover deleted items from Trash, and update directly inside the app.",
      "sync.title": "Sync PC and Android in three steps",
      "sync.subtitle":
        "No accounts, no cloud relay, and no firewall tweaks needed for normal home or office Wi-Fi.",
      "sync.s1.title": "Open Wi-Fi Sync",
      "sync.s1.body":
        "Tap Wi-Fi Sync on the device you want to host. It displays a scannable QR code and a temporary 6-digit PIN.",
      "sync.s2.title": "Scan to connect",
      "sync.s2.body":
        "Point your Android camera at the QR code to jump straight into PassGuard with host details and PIN pre-filled.",
      "sync.s3.title": "Pull, send, and merge",
      "sync.s3.body":
        "Approve the request on the receiving device, review the merge preview, and keep both vaults in sync.",
      "privacy.title": "Simple, local, and transparent",
      "privacy.lead":
        "PassGuard is designed around a straightforward promise: your vault never touches a third-party server.",
      "privacy.p1": "No cloud storage, analytics, or account registration.",
      "privacy.p2": "Encrypted backup files remain locked during local Wi-Fi transfers.",
      "privacy.p3": "Release downloads include SHA-256 checksums for verification.",
      "privacy.p4": "Open source under the project repository on GitHub.",
      "footer.releases": "Releases",
      "footer.issues": "Report an issue",
      "release.fallback": "Latest release",
    },
    vi: {
      "nav.features": "Tính năng",
      "nav.sync": "Đồng bộ Wi-Fi",
      "nav.privacy": "Quyền riêng tư",
      "chips.encrypted": "Kho cục bộ",
      "chips.noCloud": "Không cloud",
      "diagram.pc": "Máy tính Windows",
      "diagram.android": "Điện thoại Android",
      "diagram.channel": "Mạng LAN mã hóa · QR + PIN",
      "hero.title": "Mật khẩu chỉ nằm trên thiết bị của bạn.",
      "hero.lead":
        "Trình quản lý mật khẩu ưu tiên ngoại tuyến cho Windows và Android. Không tài khoản đám mây, không thuê bao — chỉ là kho dữ liệu mã hóa cục bộ đồng bộ trực tiếp qua Wi-Fi.",
      "hero.winBtn": "Tải cho Windows",
      "hero.apkBtn": "Tải cho Android",
      "hero.checksums": "Mã kiểm tra SHA-256",
      "hero.allReleases": "Tất cả phiên bản",
      "hero.source": "Mã nguồn",
      "preview.title": "Đồng bộ Wi-Fi",
      "preview.status": "Chỉ nội bộ",
      "preview.caption":
        "Quét mã QR này để mở trang PassGuard trên điện thoại — hoặc ghép đôi hai thiết bị cùng Wi-Fi.",
      "preview.pinLabel": "PIN dùng một lần",
      "preview.pinCopied": "Đã sao chép",
      "features.title": "Gọn nhẹ cho dùng hằng ngày, an tâm khi lưu trữ",
      "features.subtitle":
        "Mọi thứ đều tập trung vào việc quản lý, tìm kiếm và đồng bộ tài khoản không rườm rà.",
      "features.f1.title": "Kho dữ liệu ngoại tuyến",
      "features.f1.body":
        "Tất cả tài khoản nằm gọn trong một tệp mã hóa trên thiết bị. Mở nhanh bằng mã PIN cục bộ, vẫn giữ Master Password cho sao lưu và khôi phục.",
      "features.f2.title": "Đồng bộ Wi-Fi trực tiếp",
      "features.f2.body":
        "Chuyển bản cập nhật trực tiếp giữa PC và Android trong cùng mạng. Gửi hoặc kéo dữ liệu bằng mã QR và PIN 6 số dùng một lần.",
      "features.f3.title": "Gộp dữ liệu thông minh",
      "features.f3.body":
        "Gộp kho mật khẩu thay vì ghi đè. Xem trước mục thêm mới, cập nhật và giữ nguyên — hỗ trợ gộp 1 chạm khi hai thiết bị dùng chung mật khẩu.",
      "features.f4.title": "Nhóm, biểu tượng và cập nhật nhanh",
      "features.f4.body":
        "Phân loại tài khoản theo nhóm với bộ icon có sẵn (gồm cả dịch vụ phổ biến tại Việt Nam), khôi phục từ Thùng rác và cập nhật ngay trong ứng dụng.",
      "sync.title": "Đồng bộ PC và Android trong 3 bước",
      "sync.subtitle":
        "Không cần đăng nhập, không máy chủ trung gian, không cần chỉnh Firewall với Wi-Fi thông thường.",
      "sync.s1.title": "Mở Wi-Fi Sync",
      "sync.s1.body":
        "Nhấn Wi-Fi Sync trên thiết bị muốn phát. Ứng dụng sẽ hiện mã QR và mã PIN 6 số tạm thời.",
      "sync.s2.title": "Quét để kết nối",
      "sync.s2.body":
        "Dùng camera Android quét mã QR để mở thẳng PassGuard với địa chỉ và PIN đã điền sẵn.",
      "sync.s3.title": "Kéo, gửi và gộp",
      "sync.s3.body":
        "Xác nhận trên thiết bị nhận, xem trước bản gộp và giữ cả hai kho luôn đồng bộ.",
      "privacy.title": "Đơn giản, cục bộ và minh bạch",
      "privacy.lead":
        "PassGuard giữ một nguyên tắc rõ ràng: dữ liệu của bạn không đi qua máy chủ bên thứ ba.",
      "privacy.p1": "Không lưu trữ đám mây, không theo dõi, không cần đăng ký tài khoản.",
      "privacy.p2": "Bản sao lưu luôn ở trạng thái mã hóa trong suốt quá trình truyền qua Wi-Fi.",
      "privacy.p3": "Mỗi bản phát hành đều kèm mã kiểm tra SHA-256 để đối chiếu.",
      "privacy.p4": "Mã nguồn mở tại kho lưu trữ GitHub của dự án.",
      "footer.releases": "Phiên bản",
      "footer.issues": "Báo lỗi",
      "release.fallback": "Bản mới nhất",
    },
  };

  let currentLang = "en";
  let releaseTag = "";
  let copyTimer = null;

  function detectInitialLang() {
    try {
      const saved = localStorage.getItem("pg_lang");
      if (saved === "en" || saved === "vi") return saved;
    } catch (_) {}
    const navLang = (navigator.language || "").toLowerCase();
    return navLang.startsWith("vi") ? "vi" : "en";
  }

  function detectInitialTheme() {
    try {
      const saved = localStorage.getItem("pg_theme");
      if (saved === "light" || saved === "dark") return saved;
    } catch (_) {}
    return "light";
  }

  function formatMB(bytes) {
    if (!Number.isFinite(bytes) || bytes <= 0) return "";
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function applyLang(lang) {
    currentLang = lang === "vi" ? "vi" : "en";
    document.documentElement.lang = currentLang;
    const dict = I18N[currentLang];

    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (key && dict[key]) el.textContent = dict[key];
    });

    document.querySelectorAll(".lang-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-lang") === currentLang);
    });

    const versionEl = document.getElementById("release-version");
    if (versionEl && !releaseTag) {
      versionEl.textContent = dict["release.fallback"];
    }

    try {
      localStorage.setItem("pg_lang", currentLang);
    } catch (_) {}
  }

  function applyTheme(theme) {
    const next = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem("pg_theme", next);
    } catch (_) {}
  }

  function initScrollReveal() {
    const items = Array.from(document.querySelectorAll(".reveal"));
    if (!items.length) return;

    // Assign subtle stagger inside sibling grids/lists
    items.forEach((el) => {
      const parent = el.parentElement;
      if (!parent) return;
      const siblings = Array.from(parent.children).filter((c) => c.classList.contains("reveal"));
      const idx = siblings.indexOf(el);
      if (idx > 0) {
        el.style.setProperty("--reveal-delay", `${Math.min(idx * 75, 280)}ms`);
      }
    });

    if (!("IntersectionObserver" in window)) {
      items.forEach((el) => el.classList.add("is-visible"));
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.14, rootMargin: "0px 0px -32px 0px" }
    );

    items.forEach((el) => observer.observe(el));
  }

  function initPinCopy() {
    const btn = document.getElementById("pin-copy-btn");
    const label = document.getElementById("pin-status-label");
    if (!btn || !label) return;

    btn.addEventListener("click", async () => {
      const pin = btn.getAttribute("data-pin") || "809355";
      try {
        await navigator.clipboard.writeText(pin);
      } catch (_) {
        // Ignore clipboard denial on non-HTTPS previews
      }
      btn.classList.add("copied");
      label.textContent = I18N[currentLang]["preview.pinCopied"];
      if (copyTimer) clearTimeout(copyTimer);
      copyTimer = setTimeout(() => {
        btn.classList.remove("copied");
        label.textContent = I18N[currentLang]["preview.pinLabel"];
      }, 1600);
    });
  }

  async function loadLatestRelease() {
    const versionEl = document.getElementById("release-version");
    const winLink = document.getElementById("dl-windows");
    const apkLink = document.getElementById("dl-android");
    const winMeta = document.getElementById("dl-windows-meta");
    const apkMeta = document.getElementById("dl-android-meta");
    const checksumLink = document.getElementById("checksum-link");

    try {
      const res = await fetch(RELEASE_API, {
        headers: { Accept: "application/vnd.github+json" },
      });
      if (!res.ok) return;
      const data = await res.json();
      const assets = Array.isArray(data.assets) ? data.assets : [];

      if (data.tag_name) {
        releaseTag = data.tag_name;
        if (versionEl) versionEl.textContent = `${data.tag_name}`;
      }

      const winAsset = assets.find((a) => /\.exe$/i.test(a.name || ""));
      const apkAsset = assets.find((a) => /\.apk$/i.test(a.name || ""));
      const sumAsset = assets.find((a) => /sha256/i.test(a.name || ""));

      if (winAsset && winLink) {
        winLink.href = winAsset.browser_download_url || FALLBACK_RELEASE_URL;
        const size = formatMB(winAsset.size);
        if (winMeta && size) winMeta.textContent = `Windows x64 (.exe) · ${size}`;
      }

      if (apkAsset && apkLink) {
        apkLink.href = apkAsset.browser_download_url || FALLBACK_RELEASE_URL;
        const size = formatMB(apkAsset.size);
        if (apkMeta && size) apkMeta.textContent = `Android arm64 (.apk) · ${size}`;
      }

      if (sumAsset && checksumLink) {
        checksumLink.href = sumAsset.browser_download_url || FALLBACK_RELEASE_URL;
      }
    } catch (_) {
      // Keep graceful fallback links to /releases/latest
    }
  }

  applyTheme(detectInitialTheme());
  applyLang(detectInitialLang());
  initScrollReveal();
  initPinCopy();

  document.querySelectorAll(".lang-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      applyLang(btn.getAttribute("data-lang") || "en");
    });
  });

  const themeToggle = document.getElementById("theme-toggle");
  if (themeToggle) {
    themeToggle.addEventListener("click", () => {
      const active = document.documentElement.getAttribute("data-theme");
      applyTheme(active === "dark" ? "light" : "dark");
    });
  }

  loadLatestRelease();
})();
