// ==UserScript==
// @name         result
// @match        https://db.netkeiba.com/race/*
// @match        https://race.netkeiba.com/race/result.html*
// @exclude      https://db.netkeiba.com/race/list.html*
// @run-at       document-idle
// @grant        GM.xmlHttpRequest
// @connect      localhost
// @connect      127.0.0.1
// @connect      db.netkeiba.com
// @require      https://code.jquery.com/jquery-3.6.0.min.js
// @require      https://raw.githubusercontent.com/fr000456/ore/main/const.js?v=1
// @require      https://raw.githubusercontent.com/fr000456/ore/main/common.js?v=8
// @updateURL   https://raw.githubusercontent.com/fr000456/ore/main/result.js
// @downloadURL https://raw.githubusercontent.com/fr000456/ore/main/result.js
// @require      https://raw.githubusercontent.com/fr000456/ore/main/html.js?v=1
// ==/UserScript==

(function () {
  "use strict";
  const $ = window.jQuery || jQuery;

  function getRaceClassValue(text) {
    const matchedRaceRank = raceRank.find(([name]) => text.includes(name));
    return matchedRaceRank ? String(matchedRaceRank[1]) : null;
  }

  function hasSavedRaceSnapshot(key, snapshotId) {
    try {
      return localStorage.getItem(key) === snapshotId;
    } catch (error) {
      console.warn("[race save] 保存済み状態を確認できません。", error);
      return false;
    }
  }

  function markRaceSnapshotSaved(key, snapshotId) {
    try {
      localStorage.setItem(key, snapshotId);
    } catch (error) {
      console.warn("[race save] 保存済み状態を記録できません。", error);
    }
  }

  // race.netkeiba.com/race/result.html ではテーブルクラスが RaceTable01
  function isMainResultPage() {
    return (
      window.location.hostname === "race.netkeiba.com" &&
      window.location.pathname.startsWith("/race/result")
    );
  }

  function getResultTableSelector() {
    return isMainResultPage() ? "table.RaceTable01" : "table.race_table_01";
  }

  function waitForResultTable(callback, timeout = 15000) {
    const startedAt = Date.now();
    const check = () => {
      const table = document.querySelector(getResultTableSelector());
      const horseRows = table?.querySelectorAll('a[href*="/horse/"]').length || 0;
      if (horseRows > 0) {
        callback(table);
        return;
      }
      if (Date.now() - startedAt >= timeout) {
        console.error("[race save] 結果表の取得がタイムアウトしました。");
        return;
      }
      setTimeout(check, 250);
    };
    check();
  }

  // GM.xmlHttpRequest でURLのテキストを取得（db版ページのHTML取得用）
  function gmFetchText(url) {
    return new Promise((resolve, reject) => {
      GM.xmlHttpRequest({
        method: "GET",
        url,
        timeout: 20000,
        onload: (res) => {
          if (res.status >= 200 && res.status < 300 && res.responseText) {
            resolve(res.responseText);
          } else {
            reject(new Error(`HTTP ${res.status}: ${url}`));
          }
        },
        onerror: () => reject(new Error(`通信エラー: ${url}`)),
        ontimeout: () => reject(new Error(`タイムアウト: ${url}`)),
      });
    });
  }

  // db版ページのDOM（document または DOMParser結果）からレース情報を抽出
  function extractRaceFromDoc(doc, raceId) {
    const intro = doc.querySelector(".data_intro");
    const introText = intro?.textContent.replace(/\s+/g, " ").trim() || "";
    const dateMatch = introText.match(
      /(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日/,
    );
    const courseMatch = introText.match(
      /(東京|中山|京都|阪神|新潟|中京|札幌|函館|福島|小倉)/,
    );
    const surfaceDistanceMatch = introText.match(
      /(芝|ダ|障)[^0-9]{0,12}(\d+)\s*m/,
    );
    const raceName = intro?.querySelector("h1")?.textContent.trim() || null;

    if (!dateMatch || !courseMatch || !surfaceDistanceMatch) {
      throw new Error(
        `結果ページからレース情報を取得できません (race_id=${raceId})`,
      );
    }

    const trackCondMatch = introText.match(
      /(?:芝|ダ|障|馬場)[^0-9]*?:\s*(良|稍重|稍|重|不良|不)/,
    );
    const trackCondition = trackCondMatch
      ? { 稍重: "稍", 不良: "不" }[trackCondMatch[1]] || trackCondMatch[1]
      : null;

    const table = doc.querySelector("table.race_table_01");
    return {
      race_id: raceId,
      race_date: `${dateMatch[1]}/${dateMatch[2].padStart(2, "0")}/${dateMatch[3].padStart(2, "0")}`,
      course: courseMatch[1],
      surface: { 芝: "芝", ダ: "ダート", 障: "障害" }[surfaceDistanceMatch[1]],
      distance: Number(surfaceDistanceMatch[2]),
      race_class: getRaceClassValue(`${raceName || ""} ${introText}`),
      track_condition: trackCondition,
      declared_field_size: table
        ? Array.from(table.querySelectorAll("tr"))
            .filter((row) => row.querySelector('a[href*="/horse/"]')).length
        : null,
      race_name: raceName,
    };
  }

  async function postRaceSnapshot(race, html, sourceUrl) {
    const digest = await crypto.subtle.digest(
      "SHA-256",
      new TextEncoder().encode(html),
    );
    const hash = Array.from(new Uint8Array(digest))
      .map((byte) => byte.toString(16).padStart(2, "0"))
      .join("");
    const snapshotId = `result-${race.race_id}-${hash}`;
    const sentKey = `raceEntrySaved:result:${race.race_id}`;
    if (hasSavedRaceSnapshot(sentKey, snapshotId)) {
      return { status: "already_saved", race };
    }

    const response = await new Promise((resolve, reject) => {
      GM.xmlHttpRequest({
        method: "POST",
        url: "http://localhost:5000/save_race",
        headers: { "Content-Type": "application/json" },
        data: JSON.stringify({
          race,
          page_type: "result",
          source_url: sourceUrl,
          html,
          snapshot_id: snapshotId,
        }),
        timeout: 20000,
        onload: resolve,
        onerror: reject,
        ontimeout: () => reject(new Error("API通信がタイムアウトしました。")),
      });
    });
    if (response.status < 200 || response.status >= 300) {
      throw new Error(
        `HTTP ${response.status}: ${response.responseText || "保存に失敗しました。"}`,
      );
    }

    let responseData;
    try {
      responseData = JSON.parse(response.responseText);
    } catch (error) {
      throw new Error("APIの成功応答を解析できません。");
    }
    if (
      responseData.race_id !== race.race_id ||
      responseData.page_type !== "result" ||
      responseData.snapshot_id !== snapshotId
    ) {
      throw new Error("API応答が保存内容と一致しません。");
    }

    markRaceSnapshotSaved(sentKey, snapshotId);
    return { status: "saved", race };
  }

  async function saveResultRacePage(table) {
    const raceId = window.location.pathname.match(/\/race\/(\d{12})\/?$/)?.[1];
    if (!raceId || window.location.hostname !== "db.netkeiba.com") {
      throw new Error("結果ページまたはレースIDが不正です。");
    }
    const race = extractRaceFromDoc(document, raceId);
    const html = document.documentElement.outerHTML;
    return postRaceSnapshot(race, html, window.location.href);
  }

  // race.netkeiba.com の結果ページ用: サーバー側パーサーは db版
  // (race_table_01) 専用なので、db版結果ページのHTMLを取得して /save_race に投げる
  async function saveResultRacePageViaDb(raceId) {
    const sourceUrl = `https://db.netkeiba.com/race/${raceId}/`;
    const html = await gmFetchText(sourceUrl);
    const doc = new DOMParser().parseFromString(html, "text/html");
    if (!doc.querySelector("table.race_table_01")) {
      throw new Error("db版結果ページに結果表が見つかりません。");
    }
    const race = extractRaceFromDoc(doc, raceId);
    return postRaceSnapshot(race, html, sourceUrl);
  }

  // メインサイト結果ページのDOMからレース情報を抽出
  // (.data_intro は無いので .RaceName/.RaceData01/.RaceData02 を使う)
  function extractRaceFromMainDoc(doc, raceId) {
    const raceName =
      doc.querySelector(".RaceName")?.textContent.trim() || null;
    const data01Text =
      doc.querySelector(".RaceData01")?.textContent.replace(/\s+/g, " ").trim() ||
      "";
    const data02Text =
      doc.querySelector(".RaceData02")?.textContent.replace(/\s+/g, " ").trim() ||
      "";

    const surfaceDistanceMatch = data01Text.match(
      /(芝|ダ|障)[^0-9]{0,12}(\d+)\s*m/,
    );
    const courseMatch = data02Text.match(
      /(東京|中山|京都|阪神|新潟|中京|札幌|函館|福島|小倉)/,
    );
    const fieldMatch = data02Text.match(/(\d+)\s*頭/);

    // レース日: アクティブな開催日タブの kaisai_date を優先する。
    // ページ内には前後の日付タブのリンクも多数あるため、単に最初の
    // リンクを取ると隣の日付を拾ってしまう。次に title の「YYYY年M月D日」。
    const activeKaisaiHref = doc
      .querySelector('.Active a[href*="kaisai_date="], dd.Active a[href*="kaisai_date="]')
      ?.getAttribute("href");
    const anyKaisaiHref = doc
      .querySelector('a[href*="kaisai_date="]')
      ?.getAttribute("href");
    const kaisaiMatch = (activeKaisaiHref || anyKaisaiHref)?.match(
      /kaisai_date=(20\d{2})(\d{2})(\d{2})/,
    );
    const titleMatch = (doc.title || "").match(
      /(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日/,
    );
    let raceDate = null;
    if (kaisaiMatch) {
      raceDate = `${kaisaiMatch[1]}/${kaisaiMatch[2]}/${kaisaiMatch[3]}`;
    } else if (titleMatch) {
      raceDate = `${titleMatch[1]}/${titleMatch[2].padStart(2, "0")}/${titleMatch[3].padStart(2, "0")}`;
    }

    if (!raceDate || !courseMatch || !surfaceDistanceMatch) {
      throw new Error(
        `結果ページからレース情報を取得できません (race_id=${raceId})`,
      );
    }

    const trackCondMatch = data01Text.match(
      /(?:^|[\s/])（良|稍重|稍|重|不良|不）(?=[\s/]|$)/,
    );
    const trackCondition = trackCondMatch
      ? { 稍重: "稍", 不良: "不" }[trackCondMatch[1]] || trackCondMatch[1]
      : null;

    return {
      race_id: raceId,
      race_date: raceDate,
      course: courseMatch[1],
      surface: { 芝: "芝", ダ: "ダート", 障: "障害" }[surfaceDistanceMatch[1]],
      distance: Number(surfaceDistanceMatch[2]),
      race_class: getRaceClassValue(`${raceName || ""} ${data02Text}`),
      track_condition: trackCondition,
      declared_field_size: fieldMatch ? Number(fieldMatch[1]) : null,
      race_name: raceName,
    };
  }

  // db版が未反映の新しいレース用フォールバック:
  // 開いているメインサイト結果ページ自身のHTMLを /save_race に送る
  // (サーバー側パーサーは RaceTable01 も解釈できる)
  async function saveResultRacePageMain(raceId) {
    const race = extractRaceFromMainDoc(document, raceId);
    const html = document.documentElement.outerHTML;
    return postRaceSnapshot(race, html, window.location.href);
  }

  // 結果表から馬IDを収集（重複除去）
  function collectHorseIds(table) {
    const ids = [];
    table.querySelectorAll('a[href*="/horse/"]').forEach((a) => {
      const match = (a.getAttribute("href") || "").match(
        /horse\/([A-Za-z0-9-]*\d[A-Za-z0-9-]*)/,
      );
      if (match && !ids.includes(match[1])) ids.push(match[1]);
    });
    return ids;
  }

  // 'YYYY/MM/DD' の翌日を返す（今回のレースを保存対象に含めるため）
  function nextDay(dateStr) {
    const [y, m, d] = dateStr.split("/").map(Number);
    const dt = new Date(Date.UTC(y, m - 1, d + 1));
    return `${dt.getUTCFullYear()}/${String(dt.getUTCMonth() + 1).padStart(2, "0")}/${String(dt.getUTCDate()).padStart(2, "0")}`;
  }

  // kaiseki.js の saveAllHorsesForRace と同じロジック:
  // 隠しiframeを2枚使い最大2頭並列で馬ページを描画させ、
  // handleIframeHorsePage が /save_horse_for_race へPOST→postMessageで結果を受け取る
  async function saveAllHorsesForRace(horseIds, cutoffDate, statusEl, skipBeforeDate) {
    const results = { saved: 0, skipped: 0, failed: [] };
    const CONCURRENCY = 2;
    const total = horseIds.length;

    const iframes = [];
    for (let s = 0; s < CONCURRENCY; s++) {
      const f = document.createElement("iframe");
      f.style.position = "fixed";
      f.style.width = "1px";
      f.style.height = "1px";
      f.style.left = "-9999px";
      f.style.top = "-9999px";
      f.style.visibility = "hidden";
      document.body.appendChild(f);
      iframes.push(f);
    }

    let nextIndex = 0;
    let doneCount = 0;

    // 1頭分の処理。iframe読み込みまで行った場合は true、事前スキップなら false を返す
    async function processOne(iframe, horseId) {
      // DB事前チェック: skipBeforeDate（レース日）以前の過去走が保存済みならnetkeibaにアクセスせずスキップ
      try {
        const statusRes = await fetch(
          `http://localhost:5000/horse_save_status/${horseId}?before=${encodeURIComponent(skipBeforeDate || cutoffDate)}`,
        );
        if (statusRes.ok) {
          const status = await statusRes.json();
          if (status.skip) {
            results.skipped++;
            console.log(
              `[horse save] ${horseId} 既存スキップ: 登録済み日付=${status.saved_through_date}, 今回日付=${skipBeforeDate || cutoffDate}`,
            );
            statusEl.textContent = `[${doneCount}/${total}頭] 既存データのためスキップ (${horseId})`;
            return false;
          }
        }
      } catch (e) {
        console.warn(
          `[horse save] ${horseId} ステータス取得失敗、通常保存にフォールバック:`,
          e,
        );
      }

      statusEl.textContent = `[${doneCount}/${total}頭] 馬データ描画・保存中... (${horseId})`;

      try {
        const result = await new Promise((resolve) => {
          let resolved = false;

          const onMessage = (event) => {
            if (
              event.data?.type === "horse_saved_from_iframe" &&
              event.data.horseId === horseId
            ) {
              window.removeEventListener("message", onMessage);
              resolved = true;
              resolve(event.data);
            }
          };
          window.addEventListener("message", onMessage);

          // タイムアウト監視（12秒）
          setTimeout(() => {
            if (!resolved) {
              window.removeEventListener("message", onMessage);
              resolve({
                success: false,
                error: "タイムアウト（描画が完了しませんでした）",
              });
            }
          }, 12000);

          iframe.src = `https://db.netkeiba.com/horse/${horseId}/?from_shutuba=1&race_date=${encodeURIComponent(cutoffDate)}`;
        });

        if (!result.success) {
          results.failed.push({ horseId, reason: result.error });
        } else if (result.result?.skipped) {
          results.skipped++;
        } else {
          results.saved++;
        }
      } catch (error) {
        console.error(`[horse save] ${horseId} 失敗:`, error);
        results.failed.push({ horseId, reason: error.message });
      }
      return true;
    }

    // 各ワーカーが自分のiframeでキューから順に処理する
    async function worker(iframe) {
      while (nextIndex < horseIds.length) {
        const horseId = horseIds[nextIndex++];
        const didFetch = await processOne(iframe, horseId);
        doneCount++;
        // アクセス制限防止のためのインターバル（約1秒）。事前スキップ時はnetkeibaに
        // アクセスしていないので待機しない
        if (didFetch && nextIndex < horseIds.length) {
          statusEl.textContent = `[${doneCount}/${total}頭] 待機中...`;
          await new Promise((r) => setTimeout(r, 1000));
        }
      }
    }

    await Promise.all(iframes.map((f) => worker(f)));

    iframes.forEach((f) => {
      if (f && f.parentNode) {
        f.parentNode.removeChild(f);
      }
    });

    // 保存完了後、horseHtmlCache を破棄して最新DBデータを読めるようにする
    if (typeof horseHtmlCache !== "undefined") {
      horseIds.forEach((id) => delete horseHtmlCache[id]);
    }

    let summary = ` / 馬データ: 更新${results.saved}頭 / スキップ${results.skipped}頭`;
    if (results.failed.length > 0) {
      summary += ` / 失敗${results.failed.length}頭`;
      console.warn("[horse save] 失敗した馬:", results.failed);
    }
    statusEl.textContent = summary;
    return results;
  }

  function addResultSaveButton(table) {
    if (document.getElementById("saveRaceResult")) return;

    const controls = document.createElement("div");
    controls.style.margin = "0.75em 0";
    const button = document.createElement("button");
    button.id = "saveRaceResult";
    button.type = "button";
    button.textContent = "結果をDBに保存";
    const status = document.createElement("span");
    status.id = "saveRaceResultStatus";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    status.style.marginLeft = "0.5em";
    controls.append(button, status);
    table.parentNode.insertBefore(controls, table);

    button.addEventListener("click", async () => {
      button.disabled = true;
      status.textContent = "保存中...";
      try {
        // レーススナップショット＋結果表の保存。db版は自ページのHTML、
        // race.netkeiba.com 版は裏でdb版ページのHTMLを取得して送る
        // （サーバー側パーサーは race_table_01 専用のため）
        let saveResult;
        if (isMainResultPage()) {
          const raceId = new URLSearchParams(window.location.search).get(
            "race_id",
          );
          if (!raceId || !/^\d{12}$/.test(raceId)) {
            status.textContent = "race_idが取得できませんでした";
            return;
          }
          try {
            saveResult = await saveResultRacePageViaDb(raceId);
          } catch (dbError) {
            // db.netkeiba.com は直近のレースをまだ載せていないことがある。
            // その場合はメインサイトの結果表(RaceTable01)を直接保存する
            console.warn(
              "[race save] db版が使えないためメインページを保存:",
              dbError,
            );
            saveResult = await saveResultRacePageMain(raceId);
          }
        } else {
          saveResult = await saveResultRacePage(table);
        }
        status.textContent = saveResult.status === "already_saved"
          ? "保存成功（同一内容は保存済み） / 馬データ取得準備中..."
          : "保存成功 / 馬データ取得準備中...";

        // 出走馬の馬詳細（プロフィール＋過去走）を kaiseki.js と同じ
        // iframe描画待ちロジックで保存。カットオフはレース翌日とし、
        // 今回のレース結果も horse_data_dtl に含める。
        // スキップ判定も翌日基準にする: 出馬表保存時の saved_through_date は
        // レース日で記録されるため、当日基準だと当日結果未保存の馬まで
        // スキップされてしまう。
        const horseIds = collectHorseIds(table);
        if (horseIds.length === 0) {
          status.textContent += "（出走馬IDが見つかりません）";
        } else {
          await saveAllHorsesForRace(
            horseIds,
            nextDay(saveResult.race.race_date),
            status,
            nextDay(saveResult.race.race_date),
          );
        }
      } catch (error) {
        console.error("[race save] 結果保存失敗", error);
        status.textContent = "保存失敗";
      } finally {
        button.disabled = false;
      }
    });
  }

  (function ($$) {
    function kettou() {
      $$(".race_table_01")
        .find('a[href*="/horse/"]')
        .each(function (index) {
          ajax($$(this).attr("href")).then((html) => {
            kettouFunc(html, $$(this), index, "all");
          });
        });
    }
    function appendMenu() {
      try {
        var kaisekiUl = $$("<ul></ul>", {
          id: "kaisekiUl",
          class: "race_deta_menu",
        });

        // race_deta_menu 内に追加
        $$(".race_deta_menu").append(kaisekiUl);

        // UI構築
        kaisekiUl.append("<br><br>");
        kaisekiUl.append(
          '<li><input placeholder="血統1" type="text" id="kettou1" size="12"></li>',
        );
        kaisekiUl.append(
          '<li><input placeholder="血統2" type="text" id="kettou2" size="12"></li>',
        );
        kaisekiUl.append(
          '<li><input type="button" value="血統" id="kettou"></li>',
        );

        // イベント設定
        $$("#kettou").on("click", () => kettou());

        // 初期値
        $$("#kettou1").val("Danzig");
        $$("#kettou2").val("Nijinsky");

        // 別処理
        sonogo();
      } catch (e) {
        console.log("メニュー生成エラー:", e);
      }
    }
    function init() {
      appendMenu();
      waitForResultTable(addResultSaveButton);
    }

    init();
  })($); // ← ★ Tampermonkey jQuery を $$ として安全渡し
})();
