// ==UserScript==
// @name         horseDtlToDBSenderWithCache
// @namespace    netkeiba
// @version      3.14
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
    if (sent && !force) return { saved: true, skipped: true };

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
      return { saved: true, skipped: data.skipped === true };
    } catch (e) {
      console.error(`❌ [${horseId}] 保存失敗`, e);
      return { saved: false, skipped: false };
    }
  }

  // =========================
  // HTML抽出
  // =========================
  function getHorsePayload() {
    const horseId = location.pathname.match(/horse\/([A-Za-z0-9\-]+)/)?.[1];
    if (!horseId) return null;

    const prof = document.querySelector(".db_prof_table");
    const results = document.querySelector(".db_h_race_results");

    if (!results && !prof) return null;

    const wrapper = document.createElement("div");

    if (prof) wrapper.appendChild(prof.cloneNode(true));
    if (results) wrapper.appendChild(cloneRaceResults(results));

    return { horseId, html: wrapper.innerHTML };
  }

  function cloneRaceResults(results) {
    const clone = results.cloneNode(true);
    clone
      .querySelectorAll("[data-race-flags-warning], [data-race-flag]")
      .forEach((marker) => marker.remove());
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
      const { button, status } = addForceButton();
      button.textContent = "更新中...";
      button.disabled = true;
      updateHorseAndRaceFlags(status, false).then((succeeded) => {
        finishButtonUpdate(button, succeeded, true);
      });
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

    // 牝馬限定戦の判定: smalltxt クラスから出走条件を抽出
    const smallText = mainRaceData.querySelector(".smalltxt");
    const conditionText = smallText ? smallText.textContent : "";
    // 出走条件に「牝」が含まれ「牡」が含まれない場合のみ牝馬限定
    // 例: "牝(指)(定量)" = 牝馬限定, "牡・牝(指)(定量)" = 牡牝混合
    const isMaresOnly = (/牝/.test(conditionText) && !/牡/.test(conditionText)) ? 1 : 0;

    return {
      mares_only: isMaresOnly,
      acceleration_lap: accelerationLap,
    };
  }

  async function refreshRaceFlags(status) {
    const raceLinks = collectRaceLinks();
    const raceFlags = [];
    let failed = 0;

    // 通信前にDBを確認し、両フラグとも取得済み（nullでない）のレースはAJAXをスキップする
    status.textContent = "保存済みレースフラグをDBから確認中...";
    const existingFlags = await loadSavedRaceFlags(raceLinks);
    let savedFlagsByRaceId = new Map(
      existingFlags.map((flags) => [flags.race_id, flags]),
    );
    const targetRaceLinks = raceLinks.filter(
      (race) => !hasCompleteRaceFlags(savedFlagsByRaceId.get(race.raceId)),
    );
    const skippedCount = raceLinks.length - targetRaceLinks.length;

    for (let index = 0; index < targetRaceLinks.length; index++) {
      const race = targetRaceLinks[index];
      status.textContent =
        `レースページAJAX取得中 ${index + 1}/${targetRaceLinks.length}` +
        ` (${race.raceId})・DB取得済みスキップ${skippedCount}件・成功${raceFlags.length}件・失敗${failed}件`;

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

      if (index + 1 < targetRaceLinks.length) {
        await new Promise((resolve) =>
          setTimeout(resolve, 300 + Math.random() * 200),
        );
      }
    }

    let savedCount = 0;
    if (raceFlags.length) {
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
      savedCount = result.saved_count;
    }
    if (targetRaceLinks.length && raceFlags.length) {
      status.textContent = "保存済みレースフラグをDBから再読込中...";
      const fetchedSavedFlags = await loadSavedRaceFlags(targetRaceLinks);
      fetchedSavedFlags.forEach((flags) => {
        savedFlagsByRaceId.set(flags.race_id, flags);
      });
    }
    const mergedRaceFlags = raceLinks
      .map((race) => savedFlagsByRaceId.get(race.raceId))
      .filter(Boolean);
    return {
      total: raceLinks.length,
      updated: raceFlags.length,
      skipped: skippedCount,
      failed,
      savedCount,
      raceLinks,
      raceFlags: mergedRaceFlags,
    };
  }

  async function loadSavedRaceFlags(raceLinks) {
    const flags = [];
    for (let start = 0; start < raceLinks.length; start += 100) {
      const batch = raceLinks.slice(start, start + 100);
      const params = new URLSearchParams();
      batch.forEach((race) => params.append("race_id", race.raceId));

      const response = await fetch(
        "http://localhost:5000/race_flags?" + params.toString(),
      );
      if (!response.ok) {
        throw new Error(`レースフラグDB再読込失敗: HTTP ${response.status}`);
      }
      const data = await response.json();
      if (!data || !data.flags || typeof data.flags !== "object") {
        throw new Error("レースフラグDB再読込の応答が不正です");
      }

      batch.forEach((race) => {
        const savedFlags = data.flags[race.raceId];
        if (savedFlags) {
          flags.push({ race_id: race.raceId, ...savedFlags });
        }
      });
    }
    return flags;
  }

  function hasCompleteRaceFlags(flags) {
    return (
      flags &&
      (flags.mares_only === 0 || flags.mares_only === 1) &&
      (flags.acceleration_lap === 0 || flags.acceleration_lap === 1)
    );
  }

  function updateRaceFlagWarning(raceLink, raceId, unresolved) {
    const warningId = `raceFlagWarning-${raceId}`;
    const warning = document.getElementById(warningId);
    if (!unresolved) {
      if (warning) warning.remove();
      return;
    }

    let marker = warning;
    if (!marker) {
      marker = document.createElement("span");
      marker.id = warningId;
      marker.textContent = " ⚠";
      marker.style.color = "#d97706";
      marker.style.marginLeft = "4px";
      raceLink.insertAdjacentElement("afterend", marker);
    }
    marker.setAttribute("data-race-flags-warning", "unknown");
    marker.title = "レースフラグが未確定です";
    marker.setAttribute("aria-label", marker.title);
  }

  function setRaceFlagMark(raceLink, flagName, text, color, enabled) {
    raceLink
      .querySelectorAll(`nobr[data-race-flag="${flagName}"]`)
      .forEach((mark) => mark.remove());
    if (!enabled) return;

    const mark = document.createElement("nobr");
    mark.textContent = text;
    mark.setAttribute("data-race-flag", flagName);
    mark.style.backgroundColor = color;
    raceLink.prepend(mark);
  }

  function applyRaceFlagsToPage(raceLinks, raceFlags) {
    const linksByRaceId = new Map(
      raceLinks.map((race) => [race.raceId, race.link]),
    );
    const flagsByRaceId = new Map(
      raceFlags.map((flags) => [flags.race_id, flags]),
    );
    const isFemale = Array.from(
      document.querySelectorAll(".horse_title p"),
    ).some((paragraph) => paragraph.textContent.includes("牝"));
    const raceResultsTable = document.querySelector(".db_h_race_results");
    const finishHeader = Array.from(
      raceResultsTable?.querySelectorAll("th") || [],
    ).find((header) => header.textContent.trim().includes("着順"));
    const finishIndex = finishHeader?.cellIndex ?? -1;

    for (const race of raceLinks) {
      const flags = flagsByRaceId.get(race.raceId);
      if (!flags) continue;

      const row = race.link.closest("tr");
      const finishCell =
        finishIndex >= 0 && row ? row.cells[finishIndex] : null;
      const isWinner = finishCell?.textContent.trim() === "1";
      setRaceFlagMark(
        race.link,
        "mares_only",
        "牝",
        "pink",
        isFemale && flags.mares_only === 1,
      );
      setRaceFlagMark(
        race.link,
        "acceleration_lap",
        "加",
        "yellow",
        isWinner && flags.acceleration_lap === 1,
      );
      updateRaceFlagWarning(
        race.link,
        race.raceId,
        !hasCompleteRaceFlags(flags),
      );
    }
  }

  let updateInProgress = false;
  async function updateHorseAndRaceFlags(status, forceHorse) {
    if (updateInProgress) {
      status.textContent = "馬・レースデータを更新中です...";
      return false;
    }
    updateInProgress = true;
    try {
      const payload = getHorsePayload();
      if (!payload) {
        status.textContent = "馬データをページから取得できませんでした";
        return false;
      }

      status.textContent = "馬データをDBへ保存中...";
      const horseResult = await sendHtmlToServer(
        payload.horseId,
        payload.html,
        forceHorse,
      );
      if (!horseResult.saved) {
        status.textContent = "馬データ保存失敗。レースフラグ更新も中止しました";
        return false;
      }
      if (horseResult.skipped) {
        status.textContent =
          "馬データは更新不要のため、レースフラグの更新もスキップしました";
        return true;
      }

      status.textContent =
        "馬データ保存完了。過去レースページをAJAXで再取得中...";

      const result = await refreshRaceFlags(status);
      applyRaceFlagsToPage(result.raceLinks, result.raceFlags);

      const hasFailures = result.failed > 0;
      status.textContent =
        `レースフラグAJAX再取得完了: 新規保存${result.savedCount}件` +
        `・DB取得済み${result.skipped}件・失敗${result.failed}件` +
        `（全${result.total}件）`;
      return !hasFailures;
    } catch (error) {
      console.error("レースフラグ更新に失敗しました", error);
      status.textContent =
        `馬・レースフラグ更新失敗: ${error.message}`;
      return false;
    } finally {
      updateInProgress = false;
    }
  }

  function finishButtonUpdate(button, succeeded, automatic = false) {
    if (automatic) {
      button.textContent = "DB強制更新";
      button.style.background = "#ff9800";
    } else {
      button.textContent = succeeded ? "完了" : "一部失敗";
      button.style.background = succeeded ? "#4caf50" : "#f44336";
    }
    button.disabled = false;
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
      const succeeded = await updateHorseAndRaceFlags(status, true);
      finishButtonUpdate(btn, succeeded);
    };

    document.body.appendChild(btn);
    if (!document.body.contains(status)) {
      document.body.appendChild(status);
    }
    return { button: btn, status };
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
