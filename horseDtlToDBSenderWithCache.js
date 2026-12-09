// ==UserScript==
// @name         horseDtlToDBSenderWithCache
// @namespace    netkeiba
// @version      3.6
// @updateURL   https://raw.githubusercontent.com/fr000456/ore/main/horseDtlToDBSenderWithCache.js
// @downloadURL https://raw.githubusercontent.com/fr000456/ore/main/horseDtlToDBSenderWithCache.js
// @match        https://db.netkeiba.com/horse/*
// @grant        none
// ==/UserScript==

(function () {
  "use strict";

  let sent = false;

  // =========================
  // 送信
  // =========================
  async function sendHtmlToServer(horseId, html, force = false) {
    if (sent && !force) return;

    if (!force) {
      sent = true;
    }

    try {
      const res = await fetch("http://localhost:5000/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ horseId, html, force }),
      });

      if (!res.ok) throw new Error(`HTTP ${res.status} ${await res.text()}`);

      const data = await res.json();
      console.log(`📤 [${horseId}] 保存結果`, data);
      return true;
    } catch (e) {
      console.error(`❌ [${horseId}] 保存失敗`, e);
      return false;
    }
  }

  // =========================
  // HTML抽出
  // =========================
  function extractHtmlAndSend() {
    const horseId = location.pathname.match(/horse\/([A-Za-z0-9\-]+)/)?.[1];
    if (!horseId) return;

    const prof = document.querySelector(".db_prof_table");
    const results = document.querySelector(".db_h_race_results");

    if (!results && !prof) return;

    const wrapper = document.createElement("div");

    if (prof) wrapper.appendChild(prof.cloneNode(true));
    if (results) wrapper.appendChild(cloneRaceResults(results));

    const html = wrapper.innerHTML;

    console.log("🚀 送信開始");
    sendHtmlToServer(horseId, html);
  }

  function cloneRaceResults(results) {
    const clone = results.cloneNode(true);
    clone.querySelectorAll("[data-race-flags-warning]").forEach((warning) => {
      warning.remove();
    });
    return clone;
  }

  function getVisibleTds(tr) {
    return Array.from(tr.querySelectorAll("td")).filter((td) => {
      return (
        !td.classList.contains("TimeIndexMasterCell01") &&
        !td.classList.contains("TimeIndexMasterHeadCell01")
      );
    });
  }

  // =========================
  // 完成判定（重要）
  // =========================
  function isTableReady() {
    const rows = document.querySelectorAll(".db_h_race_results tbody tr");

    // 未出走 → OK
    if (rows.length === 0) return true;

    // 何かしらテキストがあればOK（緩め判定）
    for (const tr of rows) {
      const tds = getVisibleTds(tr);

      for (const td of tds) {
        if (td.textContent.trim()) {
          return true;
        }
      }
    }

    return false;
  }

  // =========================
  // 待機処理（安定版）
  // =========================
  function waitForCompleteTable(callback, timeout = 15000) {
    const start = Date.now();

    function check() {
      if (isTableReady()) {
        console.log("✅ テーブル完成");
        callback();
        return;
      }

      if (Date.now() - start > timeout) {
        console.warn("⏰ タイムアウト → 強制取得");
        callback();
        return;
      }

      setTimeout(check, 300);
    }

    check();
  }

  // =========================
  // 起動
  // =========================
  function waitForPageReady() {
    const table = document.querySelector(".db_h_race_results");

    if (!table) {
      setTimeout(waitForPageReady, 200);
      return;
    }

    waitForCompleteTable(() => {
      extractHtmlAndSend();
      addForceButton();
    });
  }

  function collectRaceLinks() {
    const raceLinks = [];
    const seenRaceIds = new Set();
    const links = document.querySelectorAll(".db_h_race_results a[href]");

    for (const link of links) {
      const url = new URL(link.href, location.href);
      if (/\/(list|sum|movie)\//.test(url.pathname)) continue;
      const match = url.pathname.match(/\/race\/([A-Za-z0-9]+)/);
      if (!match || seenRaceIds.has(match[1])) continue;
      seenRaceIds.add(match[1]);
      raceLinks.push({ raceId: match[1], url: url.href, link });
    }

    return raceLinks;
  }

  function parseRaceFlags(html) {
    const raceDocument = new DOMParser().parseFromString(html, "text/html");
    const mainRaceData = raceDocument.querySelector(".mainrace_data");
    if (!mainRaceData) return null;

    const lapText =
      raceDocument.querySelector(".race_lap_cell")?.textContent.trim() || "";
    const laps = lapText ? lapText.split("-").map(Number) : [];
    let accelerationLap = null;
    if (laps.length >= 3 && laps.every(Number.isFinite)) {
      const last = laps.length - 1;
      accelerationLap =
        laps[last] < laps[last - 1] && laps[last - 1] <= laps[last - 2] ? 1 : 0;
    }

    return {
      mares_only: /牝/.test(mainRaceData.textContent) ? 1 : 0,
      acceleration_lap: accelerationLap,
    };
  }

  async function refreshRaceFlags(status) {
    const raceLinks = collectRaceLinks();
    const raceFlags = [];
    let failed = 0;

    for (let index = 0; index < raceLinks.length; index++) {
      const race = raceLinks[index];
      status.textContent =
        `レースページAJAX取得中 ${index + 1}/${raceLinks.length}` +
        ` (${race.raceId})・成功${raceFlags.length}件・失敗${failed}件`;

      try {
        const response = await fetch(race.url, { cache: "no-store" });
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        const flags = parseRaceFlags(await response.text());
        if (!flags) {
          throw new Error("レース情報をHTMLから解析できませんでした");
        }
        raceFlags.push({ race_id: race.raceId, ...flags });
      } catch (error) {
        failed++;
        console.error(`レースフラグ再取得失敗 (${race.raceId})`, error);
      }

      if (index + 1 < raceLinks.length) {
        await new Promise((resolve) =>
          setTimeout(resolve, 300 + Math.random() * 200),
        );
      }
    }

    status.textContent = "レースフラグをDBへ再保存中...";
    const response = await fetch("http://localhost:5000/race_flags", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ race_flags: raceFlags, force: true }),
    });
    if (!response.ok) {
      throw new Error(`レースフラグ保存失敗: HTTP ${response.status}`);
    }
    const result = await response.json();
    return {
      total: raceLinks.length,
      updated: raceFlags.length,
      failed,
      savedCount: result.saved_count,
      raceLinks,
      raceFlags,
    };
  }

  function markRaceFlagsNeedRefresh(raceLinks, raceFlags) {
    const linksByRaceId = new Map(
      raceLinks.map((race) => [race.raceId, race.link]),
    );
    for (const flags of raceFlags) {
      const raceLink = linksByRaceId.get(flags.race_id);
      if (!raceLink) continue;

      const warningId = `raceFlagWarning-${flags.race_id}`;
      let warning = document.getElementById(warningId);
      if (!warning) {
        warning = document.createElement("span");
        warning.id = warningId;
        warning.textContent = " ⚠";
        warning.style.color = "#d97706";
        warning.style.marginLeft = "4px";
        raceLink.insertAdjacentElement("afterend", warning);
      }
      warning.setAttribute("data-race-flags-warning", "stale");
      warning.title = "フラグを保存しました。画面上の印はまだ更新されていません";
      warning.setAttribute("aria-label", warning.title);
    }
  }

  function addForceButton() {
    const btn = document.createElement("button");
    const status =
      document.getElementById("horseDtlStatus") || document.createElement("div");
    status.id = "horseDtlStatus";

    btn.textContent = "DB強制更新";

    btn.style.position = "fixed";
    btn.style.top = "10px";
    btn.style.right = "10px";
    btn.style.zIndex = "99999";

    btn.style.padding = "10px 20px";
    btn.style.fontSize = "16px";
    btn.style.fontWeight = "bold";

    btn.style.background = "#ff9800";
    btn.style.color = "white";

    btn.style.border = "none";
    btn.style.borderRadius = "8px";
    btn.style.cursor = "pointer";

    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    status.style.position = "fixed";
    status.style.top = "54px";
    status.style.right = "10px";
    status.style.zIndex = "99999";
    status.style.maxWidth = "420px";
    status.style.padding = "8px 12px";
    status.style.background = "white";
    status.style.color = "#333";
    status.style.border = "1px solid #ccc";
    status.style.borderRadius = "6px";

    btn.onclick = async () => {
      btn.textContent = "更新中...";
      btn.disabled = true;
      status.textContent = "馬データをDBへ保存中...";

      const horseId = location.pathname.match(/horse\/([A-Za-z0-9\-]+)/)?.[1];

      const prof = document.querySelector(".db_prof_table");

      const results = document.querySelector(".db_h_race_results");

      const wrapper = document.createElement("div");

      if (prof) wrapper.appendChild(prof.cloneNode(true));
      if (results) wrapper.appendChild(cloneRaceResults(results));

      const ok = await sendHtmlToServer(horseId, wrapper.innerHTML, true);

      status.textContent = ok
        ? "馬データ保存完了。過去レースページをAJAXで再取得中..."
        : "馬データ保存失敗。フラグ再取得は続行します...";

      try {
        const result = await refreshRaceFlags(status);
        if (result.savedCount > 0) {
          markRaceFlagsNeedRefresh(result.raceLinks, result.raceFlags);
        }

        const hasFailures = !ok || result.failed > 0;
        status.textContent =
          `レースフラグAJAX再取得完了: ${result.savedCount}/${result.total}件保存` +
          `・失敗${result.failed}件` +
          (ok ? "" : "。馬データ保存には失敗");
        btn.textContent = hasFailures ? "一部失敗" : "完了";
        btn.style.background = hasFailures ? "#f44336" : "#4caf50";
        btn.disabled = false;
      } catch (error) {
        console.error("レースフラグ強制更新に失敗しました", error);
        status.textContent =
          `レースフラグ更新失敗: ${error.message}` +
          (ok ? "" : "。馬データ保存にも失敗");
        btn.textContent = "一部失敗";
        btn.style.background = "#f44336";
        btn.disabled = false;
      }
    };

    document.body.appendChild(btn);
    if (!document.body.contains(status)) {
      document.body.appendChild(status);
    }
  }

  // =========================
  // エントリーポイント
  // =========================
  if (
    document.readyState === "complete" ||
    document.readyState === "interactive"
  ) {
    waitForPageReady();
  } else {
    window.addEventListener("DOMContentLoaded", waitForPageReady);
  }
})();
