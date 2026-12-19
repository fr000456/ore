// ==UserScript==
// @name         kaiseki
// @namespace    http://tampermonkey.net/
// @version      0.14
// @updateURL   https://raw.githubusercontent.com/fr000456/ore/main/kaiseki.js
// @downloadURL https://raw.githubusercontent.com/fr000456/ore/main/kaiseki.js
// @match        https://race.netkeiba.com/race/shutuba.html*
// @match        https://nar.netkeiba.com/race/shutuba.html*
// @match        https://race.netkeiba.com/race/shutuba_abroad.html*
// @match        https://db.netkeiba.com/horse/*
// @run-at       document-idle
// @grant       GM.xmlHttpRequest
// @connect     localhost
// @connect     127.0.0.1
// @connect     db.netkeiba.com
// @require https://code.jquery.com/jquery-3.6.0.min.js
// @require https://raw.githubusercontent.com/fr000456/ore/main/const.js?v=1
// @require https://raw.githubusercontent.com/fr000456/ore/main/common.js?v=9
// @require https://raw.githubusercontent.com/fr000456/ore/main/html.js?v=1
// ==/UserScript==

(function ($) {
  let kaisekiPickupPending = false;
  let lastPredictions = null;

  function showAiPickupPopup() {
    const rows = [];
    $(".Shutuba_Table tr").each(function () {
      const $row = $(this);
      const $myCell = $row.find(".my-index-cell").first();
      if (!$myCell.length) return;
      const $link = $row.find(".HorseName a").first();
      if (!$link.length) return;
      const horseId = ($link.attr("href") || "").match(/horse\/([A-Za-z0-9-]+)/);
      if (!horseId) return;
      const prediction = lastPredictions?.find((p) => p.horse_id === horseId[1]);
      if (!prediction || prediction.error || prediction.excluded) return;
      const $umaban = $row.find('td[class*="Umaban"]').first();
      const anaSort = parseFloat($row.find(".ana-index-cell").first().attr("data-ana-sort"));
      const anaRank = Number.isFinite(anaSort) && anaSort > -1e8 ? -anaSort : null;
      rows.push({
        horseNumber: $umaban.text().trim(),
        horseName: $link.text().trim(),
        probability: prediction.probability_top3 ?? prediction.probability ?? 0,
        anaRank,
      });
    });

    const topMain = rows.slice().sort((a, b) => b.probability - a.probability).slice(0, 5);
    const topAna = rows
      .filter((r) => r.anaRank !== null)
      .slice()
      .sort((a, b) => a.anaRank - b.anaRank)
      .slice(0, 5);

    const fmt = (v) => `${(v * 100).toFixed(1)}%`;
    const buildTable = (title, list, valueFn) => {
      const $wrap = $("<div>").css({ margin: "0 16px 16px 0", display: "inline-block", verticalAlign: "top" });
      $wrap.append($("<div>").css({ fontWeight: "bold", marginBottom: "6px" }).text(title));
      const $table = $("<table>").css({ borderCollapse: "collapse", fontSize: "14px" });
      const thead = $("<thead>").append(
        $("<tr>")
          .append($("<th>").css({ border: "1px solid #999", padding: "4px 10px", background: "#eee" }).text("馬番"))
          .append($("<th>").css({ border: "1px solid #999", padding: "4px 10px", background: "#eee" }).text("馬名"))
          .append($("<th>").css({ border: "1px solid #999", padding: "4px 10px", background: "#eee" }).text(title.replace(" TOP5", ""))),
      );
      const tbody = $("<tbody>");
      if (!list.length) {
        tbody.append(
          $("<tr>").append(
            $("<td colspan=\"3\">").css({ border: "1px solid #999", padding: "6px 10px" }).text("データなし"),
          ),
        );
      } else {
        list.forEach((r) => {
          tbody.append(
            $("<tr>").append(
              $("<td>").css({ border: "1px solid #999", padding: "4px 10px", textAlign: "center" }).text(r.horseNumber),
              $("<td>").css({ border: "1px solid #999", padding: "4px 10px" }).text(r.horseName),
              $("<td>").css({ border: "1px solid #999", padding: "4px 10px", textAlign: "right" }).text(valueFn(r)),
            ),
          );
        });
      }
      $table.append(thead, tbody);
      $wrap.append($table);
      return $wrap;
    };

    $(".kaiseki-pickup-popup").remove();
    const $overlay = $("<div>")
      .addClass("kaiseki-pickup-popup")
      .css({
        position: "fixed",
        inset: "0",
        background: "rgba(0,0,0,0.5)",
        zIndex: 999999,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
      })
      .on("mousedown", (e) => {
        if (e.target === $overlay[0]) $overlay.remove();
      });

    const $box = $("<div>")
      .css({
        background: "#fff",
        color: "#000",
        padding: "16px 20px",
        borderRadius: "8px",
        maxWidth: "90vw",
        maxHeight: "90vh",
        overflow: "auto",
        position: "relative",
      })
      .append(
        $("<button class='kaiseki-pickup-close'>").css({
          position: "absolute",
          top: "8px",
          right: "12px",
          cursor: "pointer",
          fontSize: "16px",
        }).text("✕"),
        $("<div style='font-weight:bold;font-size:16px;margin-bottom:12px;'>AIピックアップ（上位5頭）</div>"),
      );

    $box.find(".kaiseki-pickup-close").on("click", () => $overlay.remove());
    $box.append(
      buildTable("俺指数 TOP5", topMain, (r) => fmt(r.probability)),
      buildTable("穴指数 TOP5", topAna, (r) => `${r.anaRank}位`),
    );
    $overlay.append($box);
    $("body").append($overlay);
  }

  // -----------------------------------------------------------------------
  // 出馬表から非表示iframeとして読み込まれた馬詳細ページの処理
  // -----------------------------------------------------------------------
  if (
    window.location.hostname === "db.netkeiba.com" &&
    window.location.search.includes("from_shutuba=1")
  ) {
    handleIframeHorsePage();
    return;
  }

  if (window.__kaisekiInitDone) return;
  window.__kaisekiInitDone = true;

  // DOM揃ったら初期化
  function waitForElement(selector, callback, interval = 100, timeout = 5000) {
    const start = Date.now();
    const timer = setInterval(() => {
      if ($(selector).length) {
        clearInterval(timer);
        callback();
      } else if (Date.now() - start > timeout) {
        clearInterval(timer);
        console.warn("waitForElement timeout: " + selector);
      }
    }, interval);
  }

  async function saveShutubaRacePage() {
    const raceId = new URL(window.location.href).searchParams.get("race_id");
    if (
      window.location.hostname !== "race.netkeiba.com" ||
      !window.location.pathname.endsWith("/race/shutuba.html") ||
      !/^\d{12}$/.test(raceId || "")
    ) {
      throw new Error("出馬表ページまたはレースIDが不正です。");
    }

    const table = document.querySelector("table.Shutuba_Table");
    if (!table) {
      throw new Error("出馬表テーブルが見つかりません。");
    }

    const title = document.querySelector("title")?.textContent || "";
    const dateMatch = title.match(
      /(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日/,
    );
    const raceData = document.querySelector(".RaceData01")?.textContent || "";
    const course = document.querySelectorAll(".RaceData02 span")[1]
      ?.textContent.trim() || null;
    const distanceMatch = raceData.match(/(\d+)\s*m/);
    const surfaceMatch = raceData.match(/(芝|ダ|障)/);
    const raceName = document.querySelector(".RaceName")?.textContent.trim() ||
      null;
    const gradeTypeClass =
      document.querySelector(".RaceName .Icon_GradeType")?.className || "";
    const raceClass = getRaceClassValue(
      `${raceName || ""} ${title}`,
      gradeTypeClass,
    );

    if (!dateMatch || !course || !distanceMatch || !surfaceMatch) {
      throw new Error(
        `出馬表からレース情報を取得できません (race_id=${raceId})`,
      );
    }

    const race = {
      race_id: raceId,
      race_date: `${dateMatch[1]}/${dateMatch[2].padStart(2, "0")}/${dateMatch[3].padStart(2, "0")}`,
      course,
      surface: { 芝: "芝", ダ: "ダート", 障: "障害" }[surfaceMatch[1]],
      distance: Number(distanceMatch[1]),
      race_class: raceClass,
      declared_field_size: table.querySelectorAll("tr.HorseList").length || null,
      race_name: raceName,
    };

    const html = document.documentElement.outerHTML;
    const digest = await crypto.subtle.digest(
      "SHA-256",
      new TextEncoder().encode(html),
    );
    const hash = Array.from(new Uint8Array(digest))
      .map((byte) => byte.toString(16).padStart(2, "0"))
      .join("");
    const snapshotId = `shutuba-${raceId}-${hash}`;
    const sentKey = `raceEntrySaved:shutuba:${raceId}`;
    if (hasSavedRaceSnapshot(sentKey, snapshotId)) {
      return "already_saved";
    }

    const response = await new Promise((resolve, reject) => {
      GM.xmlHttpRequest({
        method: "POST",
        url: "http://localhost:5000/save_race",
        headers: { "Content-Type": "application/json" },
        data: JSON.stringify({
          race,
          page_type: "shutuba",
          source_url: window.location.href,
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
      responseData.race_id !== raceId ||
      responseData.page_type !== "shutuba" ||
      responseData.snapshot_id !== snapshotId
    ) {
      throw new Error("API応答が保存内容と一致しません。");
    }

    markRaceSnapshotSaved(sentKey, snapshotId);
    return "saved";
  }

  // -----------------------------------------------------------------------
  // 出馬表ボタン用: 非表示iframeによる馬ページ描画待ち保存処理
  // -----------------------------------------------------------------------

  /**
   * db.netkeiba.com の iframe 内で実行される処理:
   * テーブル描画完了を待ってから /save_horse_for_race に送信し、親へ postMessage で通知する。
   */
  function handleIframeHorsePage() {
    const horseId = window.location.pathname.match(/horse\/([A-Za-z0-9\-]+)/)?.[1];
    const urlParams = new URLSearchParams(window.location.search);
    const raceDate = urlParams.get("race_date");

    if (!horseId) {
      window.parent.postMessage({ type: "horse_saved_from_iframe", horseId: null, error: "horseId not found" }, "*");
      return;
    }

    const start = Date.now();
    const timer = setInterval(() => {
      const resultsTable = document.querySelector(".db_h_race_results");
      const rows = document.querySelectorAll(".db_h_race_results tbody tr");
      const prof = document.querySelector(".db_prof_table");
      const elapsed = Date.now() - start;

      let isReady = false;
      if (resultsTable) {
        if (rows.length > 0) {
          // 行が存在し、テキストが描画されているか判定
          for (const tr of rows) {
            if (tr.textContent.trim()) {
              isReady = true;
              break;
            }
          }
        } else if (elapsed >= 2000) {
          // 2秒待っても行が0件なら、本当に未出走馬と判定
          isReady = true;
        }
      }

      // 描画完了または最大10秒待機で送信
      if (isReady || elapsed > 10000) {
        clearInterval(timer);

        const wrapper = document.createElement("div");
        if (prof) wrapper.appendChild(prof.cloneNode(true));
        if (resultsTable) wrapper.appendChild(resultsTable.cloneNode(true));

        const extractedHtml = wrapper.innerHTML;

        fetch("http://localhost:5000/save_horse_for_race", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ horseId, html: extractedHtml, raceDate, force: false }),
        })
          .then((res) => res.json())
          .then((data) => {
            window.parent.postMessage(
              { type: "horse_saved_from_iframe", horseId, success: true, result: data },
              "*",
            );
          })
          .catch((err) => {
            window.parent.postMessage(
              { type: "horse_saved_from_iframe", horseId, success: false, error: err.message },
              "*",
            );
          });
      }
    }, 250);
  }


  // -----------------------------------------------------------------------

  async function kaiseki(aFunc, useFirstBlinker = true) {
    const a = $(".HorseName").find("a");

    $("#kaiseki").val("解析中...");

    const firstBlinkers = useFirstBlinker ? await getFirstBlinkerHorses() : [];

    // 馬IDリストを収集
    const horseIds = [];
    const horseMap = {};
    for (let index = 0; index < a.length; index++) {
      const horse = a.eq(index);
      const href = horse.attr("href");
      const match = href.match(/horse\/([A-Za-z0-9\-]+)/);

      if (!match) continue;

      const horseId = match[1].trim();
      horseIds.push(horseId);
      horseMap[horseId] = { horse, index };
    }

    if (horseIds.length === 0) {
      $("#kaiseki").val("解析");
      return;
    }

    // 対象レース日付を取得（バッチAPIに渡し、未来レースを除外するため）
    // getRaceDate() は [year, month, date] 配列を返すので YYYY/MM/DD 形式に変換
    const raceDateArr = getRaceDate ? getRaceDate() : null;
    const raceDateStr = raceDateArr
      ? `${String(raceDateArr[0]).padStart(4, "0")}/${String(raceDateArr[1]).padStart(2, "0")}/${String(raceDateArr[2]).padStart(2, "0")}`
      : null;

    // 対象レースのコース・距離・馬場を出馬表ページから取得（解析・適性判定用）
    let targetCourse = null;
    let targetDistance = null;
    let targetSurface = null;
    const raceData01 = $(".RaceData01");
    if (raceData01.length > 0) {
      const rtext = raceData01.text();
      if (rtext.includes("障")) targetCourse = "障";
      else if (rtext.includes("芝")) targetCourse = "芝";
      else if (rtext.includes("ダ")) targetCourse = "ダ";
      const distMatch = rtext.match(/(\d{4})m/);
      if (distMatch) targetDistance = parseInt(distMatch[1], 10);
      // 馬場を取得
      if (rtext.includes("芝")) targetSurface = "芝";
      else if (rtext.includes("ダ")) targetSurface = "ダート";
    }

    // JSONを受け取る関数（解析・適性）とHTMLを受け取る関数（その他）に分岐
    const jsonFuncs = [funcKaiseki, funcTekisei];
    const isJsonFunc = jsonFuncs.includes(aFunc);

    let horses = {};
    if (isJsonFunc) {
      // バッチAPIを1回呼び出し（全馬分の過去レースデータを一括取得）
      try {
        const response = await fetch("http://localhost:5000/batch_horse_data", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            horse_ids: horseIds,
            race_date: raceDateStr,
          }),
        });

        if (response.ok) {
          const result = await response.json();
          horses = result.horses || {};
        } else {
          console.error("バッチデータ取得エラー:", response.status);
        }
      } catch (e) {
        console.error("バッチデータ取得失敗:", e);
      }
    }

    const promises = [];
    for (const horseId of horseIds) {
      const { horse, index } = horseMap[horseId];

      if (isJsonFunc) {
        // 解析・適性：JSONデータを渡す
        const horseData = horses[horseId] || {
          horse_id: horseId,
          horse_name: null,
          sire: null,
          dam: null,
          banushi: null,
          race_history: [],
        };
        const p = aFunc(horseData, horse, index, firstBlinkers, targetCourse, targetDistance, targetSurface);
        promises.push(p);
      } else {
        // 馬場・ローテ・内回り・備考・血統など：従来通りHTMLを渡す
        const p = getHtmlFromMap(horseId).then((html) => {
          if (!html) return;
          setIndex(html);
          return aFunc(html, horse, index, firstBlinkers);
        });
        promises.push(p);
      }
    }

    await Promise.all(promises);

    changeCss();

    $("#kaiseki").val("解析");
  }

  // ページ初期化
  function initPageWrapper() {
    try {
      initPage(); // あなたの initPage 関数
    } catch (e) {
      console.error("initPage error:", e);
    }
  }

  waitForElement("#AllRaceSubMenu, #shutuba_menu", initPageWrapper);

  //functionたち
  const initFunc = function (html, a, index) {
    changeTableDtl(a, index);
  };

  const funcKaiseki = function (horseData, a, index, firstBlinkers, targetCourse, targetDistance, targetSurface) {
    doKaiseki(horseData, a, firstBlinkers, targetCourse, targetDistance, targetSurface);
  };

  const funcTekisei = function (horseData, a, index) {
    tekisei(horseData, index);
    return Promise.resolve();
  };

  function initPage() {
    //ボタン追加
    addButton();
    //イベント追加
    bindFunc();
    //定数設定
    setConst();
    changeTableHd();
    kaiseki(initFunc, false);

    //とりあえず
    $("#AllRaceSubMenu").append(
      '<input type="button" value="HTMLキャッシュ破棄" id="clearHorseCache">',
    );
    $("#clearHorseCache").on("click", () => {
      const count = Object.keys(horseHtmlCache).length;

      for (const k in horseHtmlCache) {
        delete horseHtmlCache[k];
      }

      console.log(`🗑️ horseHtmlCache を ${count} 件削除`);
      alert(`horseHtmlCache を ${count} 件削除しました`);
    });

    // AI予想ボタン追加
    $("#AllRaceSubMenu").append(
      '<input type="button" value="AI予想" id="aiPredict"> ' +
      '<input type="button" value="過去検証" id="aiBacktest"> ' +
      '<input type="button" value="AIピックアップ" id="aiPickup">',
    );
    if (
      window.location.hostname === "race.netkeiba.com" &&
      window.location.pathname.endsWith("/race/shutuba.html")
    ) {
      $("#AllRaceSubMenu").append(
        ' <input type="button" value="出馬表をDBに保存" id="saveRaceEntry"> ' +
        '<span id="saveRaceEntryStatus" role="status" aria-live="polite"></span>',
      );
      $("#saveRaceEntry").on("click", async function () {
        const button = $(this);
        const status = $("#saveRaceEntryStatus");
        button.prop("disabled", true);

        try {
          // ① race_master / race_entry / race_entry_snapshot に保存（既存処理）
          status.text("出馬表保存中...");
          const raceResult = await saveShutubaRacePage();
          status.text(
            raceResult === "already_saved"
              ? "出馬表保存済み / 馬データ取得準備中..."
              : "出馬表保存成功 / 馬データ取得準備中...",
          );

          // ② レース日付を取得（タイトルから: "2026年11月1日" 形式）
          const title = $("title").text();
          const dateMatch = title.match(
            /(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日/,
          );
          if (!dateMatch) {
            throw new Error("レース日付をタイトルから取得できません");
          }
          const raceDate = `${dateMatch[1]}/${dateMatch[2].padStart(2, "0")}/${dateMatch[3].padStart(2, "0")}`;

          // ③ 出馬表から horse_id リストを収集
          const horseIds = [];
          $(".HorseName")
            .find("a")
            .each(function () {
              const href = $(this).attr("href");
              if (href) {
                const match = href.match(/horse\/([A-Za-z0-9\-]+)/);
                if (match && !horseIds.includes(match[1])) {
                  horseIds.push(match[1]);
                }
              }
            });

          if (horseIds.length === 0) {
            status.text("出馬表保存成功（出走馬のIDが見つかりません）");
            return;
          }

          // ④ 各馬の過去走データを順次取得・更新（raceDate より前のみ保存）
          await saveAllHorsesForRace(horseIds, raceDate, status);
        } catch (error) {
          console.error("[race save] 出馬表保存失敗", error);
          status.text("保存失敗: " + error.message);
        } finally {
          button.prop("disabled", false);
        }
      });
    }
    $("#aiPredict").on("click", function () {
      aiPredict(false);
    });
    $("#aiBacktest").on("click", function () {
      aiPredict(true);
    });
    $("#aiPickup").on("click", function () {
      if ($(".my-index-cell").length) {
        showAiPickupPopup();
      } else {
        kaisekiPickupPending = true;
        aiPredict(false);
      }
    });
  }

  function changeCss() {
    $(".HorseList td").css(horseCss);
    $(".HorseInfo").removeClass("HorseInfo");
    $(".Jockey").removeClass("Jockey");
    $(".Trainer").removeClass("Trainer");
    $(".selectBox").removeClass("selectBox");

    $(".Shutuba_Table")
      .find("tbody")
      .find("tr")
      .mouseover(function () {
        $(".Selected").removeClass("Selected");
        $(this).attr("style", "background-color:#C2EEFF");
        //$(this).attr("style","background-color:#fdf2c1");
      });
    $(".Shutuba_Table")
      .find("tbody")
      .find("tr")
      .mouseout(function () {
        $(this).attr("style", "background-color:");
      });
  }

  function bindFunc() {
    $("#kaiseki").on("click", function () {
      kaiseki(funcKaiseki);
    });
    $("#baba").on("click", function () {
      kaiseki(babakaiseki, false);
    });
    $("#tekisei").on("click", function () {
      kaiseki(funcTekisei, false);
    });
    $("#kettou").on("click", function () {
      kaiseki(kettouFunc, false);
    });
    $("#rota").on("click", function () {
      kaiseki(rotation, false);
    });
    $("#uchi").on("click", function () {
      kaiseki(uchimawari, false);
    });
    $("#bikou").on("click", function () {
      kaiseki(bikou, false);
    });

    //血統初期値
    $("#AllRaceSubMenu")
      .append('<input type="button" value="ボールドルーラ―" id="bold">')
      .append('<input type="button" value="Vice Regent" id="vice">')
      .append('<input type="button" value="Danzig" id="danzig">');
    $("#bold").on("click", function () {
      bold();
    });
    $("#vice").on("click", function () {
      vice();
    });
    $("#danzig").on("click", function () {
      danzig();
    });
  }

  function kettou() {
    kaiseki(kettouFunc, false);
  }

  function bold() {
    $("#kettou1").val("Secretariat");
    $("#kettou2").val("Storm");
    kettou();
  }

  function vice() {
    $("#kettou1").val("Vice Regent");
    $("#kettou2").val("");
    kettou();
  }

  function danzig() {
    $("#kettou1").val("Danzig");
    $("#kettou2").val("Nijinsky");
    kettou();
  }

  function setConst() {
    //コース
    if ($(".RaceData01").find('span:contains("障")').length > 0) {
      course = "障";
    } else if ($(".RaceData01").find('span:contains("芝")').length > 0) {
      course = "芝";
    } else if ($(".RaceData01").find('span:contains("ダ")').length > 0) {
      course = "ダ";
    }
  }

  function parseRaceData(html) {
    return $("<div>").html(html).find("#data").find("tbody").find("tr");
  }

  function rotation(html, a, index) {
    const data = parseRaceData(html);

    let yasumi = [0, 0, 0, 0];
    let futu = [0, 0, 0, 0];
    let ni = [0, 0, 0, 0];
    let san = [0, 0, 0, 0];
    let tukai = [0, 0, 0, 0];
    let count = 0;
    let pDate = null;

    for (let i = data.length - 1; i >= 0; i--) {
      const tr = data.eq(i);
      const date = tr
        .find("td")
        .eq(hidukeIndex)
        .text()
        .trim()
        .slice(-10)
        .split("/");

      if (pDate != null) {
        if (kankaku(date, pDate) > 90) {
          //リセット
          count = 0;
          yasumi = getTyakujun(yasumi, tr);
        } else if (kankaku(date, pDate) > 53) {
          count = 0;
          futu = getTyakujun(futu, tr);
        }
      } else {
        yasumi = getTyakujun(yasumi, tr);
      }

      if (count == 1) {
        ni = getTyakujun(ni, tr);
      } else if (count == 2) {
        san = getTyakujun(san, tr);
      } else if (count > 2) {
        tukai = getTyakujun(tukai, tr);
      }

      count++;
      pDate = date;
    }

    switch (a.find("#tataki").val()) {
      case "0":
        addSeiseki($("#rotaTd" + index), futu);
        break;
      case "1":
        addSeiseki($("#rotaTd" + index), yasumi);
        break;
      case "2":
        addSeiseki($("#rotaTd" + index), ni);
        break;
      case "3":
        addSeiseki($("#rotaTd" + index), san);
        break;
      case "4":
        addSeiseki($("#rotaTd" + index), tukai);
        break;
    }
  }

  function addTatakiHtml(a, tatakiFlg) {
    const tatakiHidden = $("<input></input>", {
      type: "hidden",
      id: "tataki",
      value: tatakiFlg,
    });
    a.append(tatakiHidden);
  }

  function babakaiseki(html, a, index) {
    const data = parseRaceData(html);

    let seisekiVal = [0, 0, 0, 0];
    const babaVal = ["", "", "", ""];

    const babaMap = [
      { id: "#ryou", val: "良", index: 0 },
      { id: "#yaya", val: "稍", index: 1 },
      { id: "#omo", val: "重", index: 2 },
      { id: "#fu", val: "不", index: 3 },
    ];

    babaMap.forEach(({ id, val, index: idx }) => {
      if ($(id).prop("checked")) {
        babaVal[idx] = val;
      }
    });

    // 距離欄に馬場指定があれば馬場成績もそれに合わせる（getTyakujunはグローバルcourseを見る）
    const kyoriSurface = parseKyoriFilter($("#kyori").val()).surface;
    const prevCourse = course;
    if (kyoriSurface === "芝") course = "芝";
    else if (kyoriSurface === "ダート") course = "ダ";
    else if (kyoriSurface === "障害") course = "障";

    try {
      seisekiVal = getSeisekiVal(data, babaIndex, babaVal);
    } finally {
      course = prevCourse;
    }

    addSeiseki($("#babaTd" + index), seisekiVal);
  }

  function uchimawari(html, a, index) {
    const data = parseRaceData(html);

    if (data.length == 0) {
      return false;
    }

    let seisekiVal = [0, 0, 0, 0];

    for (let i = 0; i < corseUchi.length; i++) {
      const tgtTr = data
        .find("td:eq(" + corseIndex + "):contains(" + corseUchi[i][0] + ")")
        .parent()
        .find("td:eq(" + kyoriIndex + "):contains(" + corseUchi[i][1] + ")")
        .parent();
      for (let j = 0; j < tgtTr.length; j++) {
        seisekiVal = getTyakujun(seisekiVal, tgtTr.eq(j));
      }
    }

    addSeiseki($("#corseTd" + index), seisekiVal);
  }

  function bikou(html, a, index) {
    const data = parseRaceData(html);
    if (data.length == 0) {
      return false;
    }

    const td = data.find("td");
    const bikouVal = td.eq(bikouIndex).html();

    $("#bikouTd" + index).text(bikouVal.replace(/&nbsp;/g, ""));
  }

  // --- JSONデータ用ヘルパー関数（tekisei等で使用） ---

  function getSeisekiValFromJson(raceHistory, field, targetVals) {
    const result = [0, 0, 0, 0];
    for (const race of raceHistory) {
      const val = race[field];
      if (targetVals.length === 0 || targetVals.includes(val)) {
        const finish = race.finish_position;
        if (finish != null && finish <= 4) {
          result[finish - 1]++;
        } else if (finish != null) {
          result[3]++;
        }
      }
    }
    return result;
  }

  // 距離絞り込み値（例: "芝1200", "ダ1700", "1400m", "1200"）を距離と馬場に分解
  function parseKyoriFilter(kyoriVal) {
    const s = String(kyoriVal || "").trim();
    const distance = parseInt(s.replace(/[^0-9]/g, ""), 10);
    let surface = null;
    if (s.includes("芝")) surface = "芝";
    else if (s.includes("ダ")) surface = "ダート";
    else if (s.includes("障")) surface = "障害";
    return { distance: Number.isNaN(distance) ? null : distance, surface };
  }

  function matchKyoriFilter(race, filter) {
    if (filter.distance != null && race.distance != filter.distance) return false;
    if (filter.surface && normSurface(race.surface) !== filter.surface) return false;
    return true;
  }

  // "芝"/"ダート"/"ダ"/"障害"/"障" 等を "芝"/"ダート"/"障害" に正規化
  function normSurface(s) {
    s = s || "";
    if (s.includes("障")) return "障害";
    if (s.includes("ダ")) return "ダート";
    if (s.includes("芝")) return "芝";
    return s;
  }

  function addTuukaFromJson(tgt, raceHistory) {
    if (raceHistory.length === 0) return;
    const firstRace = raceHistory[0];
    const tuukaVal = firstRace.passing_order || "";
    const color = firstRace.last_3f_rank != null ? `rank_${firstRace.last_3f_rank}` : null;
    const colorMap = {
      rank_1: classR1ml,
      rank_2: classR2ml,
      rank_3: classR3ml,
    };
    const cssClass = colorMap[color];
    if (cssClass) {
      tgt.text(tuukaVal).addClass(cssClass);
    } else {
      tgt.text(tuukaVal);
    }
  }

  function tekisei(horseData, index) {
    const raceHistory = horseData.race_history || [];

    if (raceHistory.length == 0) {
      return false;
    }
    let seisekiVal = [0, 0, 0, 0];

    const kyoriVal = $("#kyori").val();
    const corseVal = $("#corse").val();
    const kyoriFilter = parseKyoriFilter(kyoriVal);

    // 表示成績は馬場ごとに独立して集計。
    // 距離欄に馬場指定（芝/ダ/障）があればそれを優先し、なければページの馬場を使う
    const pageSurface =
      course === "芝" ? "芝" : course === "ダ" ? "ダート" : course === "障" ? "障害" : null;
    const displaySurface = kyoriFilter.surface || pageSurface;
    const displayRaces = raceHistory.filter(
      (r) => !displaySurface || normSurface(r.surface) === displaySurface
    );

    const hidariSeisekiVal = getSeisekiValFromJson(displayRaces, "course", corseHidari);
    //左回り
    if (corseHidari.includes(corseVal)) {
      addSeiseki($("#hidariTd" + index), hidariSeisekiVal);
    } else {
      //右回り（左回りレースを除外）
      const migiRaces = displayRaces.filter(
        (r) => !corseHidari.includes(r.course || "")
      );
      const migiSeisekiVal = getSeisekiValFromJson(migiRaces, "course", []);
      addSeiseki($("#migiTd" + index), migiSeisekiVal);
    }
    //コース
    const corseRaces = displayRaces.filter((r) => r.course == corseVal);
    seisekiVal = getSeisekiValFromJson(corseRaces, "course", []);
    addSeiseki($("#corseTd" + index), seisekiVal);

    //距離
    const kyoriRaces = displayRaces.filter((r) => matchKyoriFilter(r, kyoriFilter));
    seisekiVal = getSeisekiValFromJson(kyoriRaces, "distance", []);
    addSeiseki($("#kyoriTd" + index), seisekiVal);

    //両方
    const ryouRaces = displayRaces.filter(
      (r) => r.course == corseVal && matchKyoriFilter(r, kyoriFilter)
    );
    seisekiVal = getSeisekiValFromJson(ryouRaces, "distance", []);
    addSeiseki($("#ryouTd" + index), seisekiVal);

    //通過順
    addTuukaFromJson($("#tuukaTd" + index), raceHistory);
  }

  function tataki(raceHistory, targetDate) {
    let ren = 1;
    let prevDate = targetDate;
    let lastIndex = 0;
    for (let index = 0; index < 4; index++) {
      if (index == raceHistory.length) {
        return 0;
      }
      const race = raceHistory[index];
      const dateStr = race.race_date || "";
      const date = dateStr.split("/").map(Number);

      if (index == 0) {
        //前走
        if (kankaku(prevDate, date) < 9) {
          //連闘
          ren = -1;
        } else if (kankaku(prevDate, date) < 17) {
          //中一週
          ren = 10;
        }
        if (kankaku(prevDate, date) > 90) {
          //休み明け
          return 1;
        } else if (kankaku(prevDate, date) > 60) {
          //なんもなし
          return 0;
        }
      } else {
        //前々走 or 前々々走
        if (kankaku(prevDate, date) > 53) {
          //叩き二走目 or 三走目
          return (index + 1) * ren;
        }
      }
      prevDate = date;
      lastIndex = index;
    }
    return lastIndex * ren;
  }

  function syoukyu(raceHistory) {
    //前走が1着
    if (raceHistory[0].finish_position === 1) {
      return false;
    }
    //前々走がＯＰ以上（DBのrace_classは0-9の数値文字列、5以上がOP以上）
    const prevClass = parseInt(raceHistory[1].race_class, 10);
    if (!isNaN(prevClass) && prevClass >= 5) {
      return false;
    }
    //前々走が1着以外
    if (raceHistory[1].finish_position !== 1) {
      return false;
    }
    return true;
  }

  function kyori(raceHistory, targetDistance, targetSurface) {
    // 目標距離が不明な場合は判定不可
    if (!targetDistance) return false;
    // 前走が同距離ではない
    if (raceHistory[0].distance !== targetDistance) {
      return false;
    }
    // 前走が同馬場ではない
    if (raceHistory[0].surface !== targetSurface) {
      return false;
    }
    // 二戦以上経験している（同距離・同馬場の出走が1回だけ）
    const sameDistSurfaceCount = raceHistory.filter((r) => r.distance === targetDistance && r.surface === targetSurface).length;
    if (sameDistSurfaceCount !== 1) {
      return false;
    }
    // 二走前以前に同馬場でその距離以下の出走がない
    const pastDistances = raceHistory.slice(1).filter((r) => r.surface === targetSurface).map((r) => r.distance).filter((d) => d != null);
    return !pastDistances.some((d) => d <= targetDistance);
  }

  function syougai(raceHistory, targetCourse) {
    //そもそも障害レースではない
    if (targetCourse !== "障") {
      return false;
    }
    return raceHistory.filter((r) => (r.surface || "").includes("障")).length === 1;
  }

  function dirt(raceHistory, targetSurface) {
    //そもそもダートレースではない
    if (targetSurface !== "ダート") {
      return false;
    }
    return raceHistory.filter((r) => (r.surface || "").includes("ダ")).length === 1;
  }

  function hatsu(raceHistory, targetCourse) {
    // 過去に targetCourse で走ったことがないかチェック
    return (
      raceHistory.filter((r) => (r.surface || "").includes(targetCourse)).length ===
      0
    );
  }

  function getRaceDate() {
    const title = $("title").text();
    const year = title.substr(title.lastIndexOf("年") - 4, 4);
    const month = title.slice(
      title.lastIndexOf("年") + 1,
      title.lastIndexOf("月"),
    );
    const date = title.slice(
      title.lastIndexOf("月") + 1,
      title.lastIndexOf("日"),
    );

    return [year, month, date];
  }

  function getRaceId() {
    const url = window.location.href;
    const match = url.match(/race_id=([A-Za-z0-9]+)/);
    return match ? match[1] : null;
  }

  let firstBlinkersCache = null;

  async function getFirstBlinkerHorses() {
    if (firstBlinkersCache !== null) {
      return firstBlinkersCache;
    }

    const raceId = getRaceId();
    if (!raceId) return [];

    return new Promise((resolve) => {
      const iframe = document.createElement("iframe");
      iframe.style.display = "none";
      iframe.src = `https://race.netkeiba.com/race/newspaper.html?race_id=${raceId}&rf=shutuba_submenu`;

      iframe.onload = function () {
        setTimeout(() => {
          try {
            const iframeDoc =
              iframe.contentDocument || iframe.contentWindow.document;
            const $iframeDoc = $(iframeDoc);
            const firstBlinkers = [];

            $iframeDoc.find(".Horse02").each(function () {
              const $horse = $(this);
              const $mark = $horse.find(".Mark.First");
              if ($mark.length > 0) {
                const horseLink = $horse.find("a").first();
                const horseId = horseLink
                  .attr("href")
                  ?.match(/horse\/([A-Za-z0-9\-]+)/)?.[1];
                if (horseId) {
                  firstBlinkers.push(horseId);
                }
              }
            });

            document.body.removeChild(iframe);
            firstBlinkersCache = firstBlinkers;
            resolve(firstBlinkers);
          } catch (e) {
            console.error("iframe access error:", e);
            document.body.removeChild(iframe);
            resolve([]);
          }
        }, 3000);
      };

      iframe.onerror = function () {
        console.error("iframe load error");
        document.body.removeChild(iframe);
        resolve([]);
      };

      document.body.appendChild(iframe);
    });
  }

  function analyzeRaceData(raceHistory, raceDate, targetCourse, targetDistance, targetSurface) {
    const hatsuFlag = hatsu(raceHistory, targetCourse);
    return {
      hatsu: hatsuFlag,
      dirt: dirt(raceHistory, targetSurface),
      syougai: syougai(raceHistory, targetCourse),
      syoukyu: raceHistory.length > 1 ? syoukyu(raceHistory) : false,
      kyori: hatsuFlag ? false : kyori(raceHistory, targetDistance, targetSurface),
      tataki: tataki(raceHistory, raceDate),
    };
  }

  function addMarks(a, flags, firstBlinkers) {
    if (flags.syougai) addMark(a, txtSyougai, colSyougai);
    if (flags.kyori) addMark(a, txtKyori, colKyori);

    let tatakiFlg = flags.tataki;
    if (tatakiFlg < 0) {
      addMark(a, txtRen, colRen); //連闘
      tatakiFlg = tatakiFlg * -1;
    }
    if (tatakiFlg > 9) {
      addMark(a, txtNaka, colNaka); //中一週
      tatakiFlg = tatakiFlg / 10;
    }
    switch (tatakiFlg) {
      case 0:
        break; //なんもなし
      case 1:
        addMark(a, txtYa, colYa);
        break; //休み明け
      case 2:
        addMark(a, txtNi, colNi);
        break; //二走目
      case 3:
        addMark(a, txtSan, colSan);
        break; //三走目
    }
    addTatakiHtml(a, tatakiFlg);

    if (flags.syoukyu) addMark(a, txtSyo, colSyo);
    if (flags.hatsu) addMark(a, txtHatsu, colHatsu);
    if (flags.dirt) addMark(a, txtDa, colDa);

    const horseId = a.attr("href")?.match(/horse\/([A-Za-z0-9\-]+)/)?.[1];
    if (firstBlinkers && horseId && firstBlinkers.includes(horseId)) {
      addMark(a, txtBlinker, colBlinker);
    }
  }

  // レース情報を取得
  function getRaceInfo() {
    const raceName = $(".RaceName").text().trim();
    const raceData01 = $(".RaceData01").text();
    const raceData02 = $(".RaceData02").text();

    // クラス判定
    let division = null;
    if (raceData02.includes("未勝利")) {
      division = "maiden";
    } else if (raceData02.includes("オープン")) {
      division = "open";
    } else if (raceName.includes("G1") || raceName.includes("G2") || raceName.includes("G3")) {
      division = "gi";
    } else {
      division = "condition";
    }

    // 馬場・距離
    let surface = null;
    let distance = null;
    if (raceData01.includes("芝")) {
      surface = "芝";
    } else if (raceData01.includes("ダ")) {
      surface = "ダート";
    }
    const distMatch = raceData01.match(/(\d{3,4})m/);
    if (distMatch) {
      distance = parseInt(distMatch[1], 10);
    }

    return { division, surface, distance };
  }

  // 好走パターン / 注意パターンの判定（featuresの値からルールベースで抽出）
  function matchRunPatterns(features, raceInfo) {
    const good = [];
    const warn = [];
    if (!features) return { good, warn };

    const num = (v) => (typeof v === "number" ? v : null);
    const division = raceInfo?.division;

    // --- 好走サイン ---
    if ((num(features.recent_3_top3_rate) ?? 0) >= 0.5)
      good.push("近走好調(3走で2回以上3着内)");
    const lastFinish = num(features.last_finish);
    if (lastFinish !== null && lastFinish <= 3) good.push("前走3着内");
    const prevMargin = num(features.prev_margin);
    if (
      lastFinish !== null &&
      lastFinish > 3 &&
      lastFinish <= 8 &&
      prevMargin !== null &&
      prevMargin <= 1.0
    ) {
      if (division === "maiden") {
        good.push("前走1秒差以内の接戦（未勝利戦）");
      }
    }
    // 前走1着かつクラス上げ（芝1600・中距離・長距離2000-2400・長距離2400+）
    if (features.is_class_up === 1 && lastFinish === 1) {
      const surface = raceInfo?.surface;
      const distance = raceInfo?.distance;
      if (surface === "芝" && distance === 1600) {
        good.push("前走1着かつクラス上げ（芝1600）");
      } else if (distance !== null && distance > 1400 && distance <= 2000) {
        good.push("前走1着かつクラス上げ（中距離）");
      } else if (distance !== null && distance >= 2000 && distance <= 2400) {
        good.push("前走1着かつクラス上げ（長距離2000-2400）");
      } else if (distance !== null && distance > 2400) {
        good.push("前走1着かつクラス上げ（長距離2400+）");
      }
    }
    if (
      (num(features.target_course_experience_count) ?? 0) > 0 &&
      (num(features.top3_rate_target_course) ?? 0) >= 0.5
    )
      good.push("コース適性あり");
    if (
      (num(features.target_distance_surface_experience_count) ?? 0) > 0 &&
      (num(features.top3_rate_target_distance_surface) ?? 0) >= 0.5
    )
      good.push("距離・馬場適性あり");
    if (features.is_class_down === 1 && (num(features.target_race_class) ?? 9) > 1)
      good.push("クラス下げ");
    if (features.is_course_change === 1) {
      const pairCondCount = num(features.course_transition_pair_cond_count);
      const pairCondRate = num(features.course_transition_pair_cond_top3_rate);
      if (
        pairCondCount !== null &&
        pairCondCount > 0 &&
        pairCondRate !== null &&
        pairCondRate >= 0.5
      )
        good.push("今回場替わり×過去場替わり好調");
    }
    // 会場ペアのみ（馬場・距離不問）の course_transition_pair は
    // 芝ダートを超えた誤マッチになるため「同じ遷移」には使わない
    const transitionLevels = [
      [
        "course_transition_pair_full_count",
        "course_transition_pair_full_top3_rate",
      ],
      [
        "course_transition_pair_cond_count",
        "course_transition_pair_cond_top3_rate",
      ],
    ];
    for (const [countKey, rateKey] of transitionLevels) {
      const count = num(features[countKey]);
      const rate = num(features[rateKey]);
      if (count !== null && count > 0 && rate !== null && rate >= 0.5) {
        // 条件戦・ダート・芝・短距離のいずれかで発火
        const isConditionRace = division === "condition";
        const isDirt = raceInfo?.surface === "ダート";
        const isTurf = raceInfo?.surface === "芝";
        const isShort = raceInfo?.distance !== null && raceInfo?.distance <= 1400;
        if (isConditionRace || isDirt || isTurf || isShort) {
          good.push("同じ遷移で好走経験");
        }
        break;
      }
    }
    const last3fRank = num(features.prev_last_3f_rank);
    if (last3fRank !== null && last3fRank <= 3) good.push("前走上がり3F上位");
    if (last3fRank === 1 && features.is_distance_expanding === 1) {
      good.push("前走上がり3F最速×距離延長");
    }
    const passingFirst = num(features.prev_passing_first);
    if (passingFirst !== null && passingFirst <= 3 && features.is_distance_shortening === 1) {
      // 未勝利戦・芝1600・芝2000・ダート1200・中距離のいずれかで発火
      const isMaiden = division === "maiden";
      const isTurf1600 = raceInfo?.surface === "芝" && raceInfo?.distance === 1600;
      const isTurf2000 = raceInfo?.surface === "芝" && raceInfo?.distance === 2000;
      const isDirt1200 = raceInfo?.surface === "ダート" && raceInfo?.distance === 1200;
      const isMiddle = raceInfo?.distance !== null && raceInfo?.distance > 1400 && raceInfo?.distance <= 2000;
      if (isMaiden || isTurf1600 || isTurf2000 || isDirt1200 || isMiddle) {
        good.push("前走序盤から前付け×距離短縮");
      }
    }
    const weightVsPrev = num(features.weight_vs_prev);
    if (weightVsPrev !== null && weightVsPrev <= -4) {
      if (division === "maiden") {
        good.push("当日馬体重前走比-4kg以上（未勝利戦）");
      }
    }
    if (features.is_promotion_2nd === 1) good.push("昇級二戦目");
    if (features.is_dirt_2nd === 1) good.push("ダート二戦目");
    if (features.is_shortening_2nd === 1) good.push("距離短縮二戦目");

    // --- 注意サイン ---
    if (features.is_unwon_maiden_class_challenge === 1)
      warn.push("未勝利クラス挑戦");
    if (features.is_long_break === 1 || (num(features.days_since_last_race) ?? 0) >= 90)
      warn.push("休み明け");
    if (features.is_class_up === 1 && (num(features.target_race_class) ?? 0) > 1)
      warn.push("クラス上げ");
    if (
      (lastFinish !== null && lastFinish >= 10) ||
      (prevMargin !== null && prevMargin >= 3.0)
    )
      warn.push("前走大敗");
    if (features.is_win_then_poor_finish_2nd === 1)
      warn.push("勝って凡走の2戦目");
    if (features.is_course_change === 1) {
      const pairCondCount = num(features.course_transition_pair_cond_count);
      const pairCondRate = num(features.course_transition_pair_cond_top3_rate);
      if (
        pairCondCount !== null &&
        pairCondCount >= 2 &&
        pairCondRate !== null &&
        pairCondRate < 0.34
      )
        warn.push("今回条件への場替わり不調");
    }
    const courseWinlessRate = num(features.course_winless_top3_rate);
    if (courseWinlessRate !== null && courseWinlessRate >= 0.4)
      warn.push("コース未勝利のtop3常連");
    if (features.promotion_2nd_prev_result_ignored === 1) {
      const actualFinish = num(features.promotion_2nd_prev_actual_finish);
      warn.push(
        `昇級初戦${actualFinish !== null ? `(${actualFinish}着)` : ""}は評価から除外`
      );
    }

    return { good, warn };
  }

  // 脚質・枠・フィールド展開の人間向け注釈（指数ポップアップ用）
  function describeStyleContext(features) {
    const lines = [];
    if (!features) return lines;
    const num = (v) => (typeof v === "number" ? v : null);
    const pct = (v) => (v === null ? "?" : `${Math.round(v * 100)}%`);

    // 馬の主脚質（対象馬場の直近走から判定）
    const dom = num(features.style_dominant_group);
    const styleName =
      dom === 0 ? "逃げ" : dom === 1 ? "中団" : dom === 2 ? "差し" : null;
    const sample = num(features.style_sample_count);
    if (styleName) {
      lines.push(`脚質: ${styleName}${sample ? `(対象馬場${sample}走)` : ""}`);
    }
    const fr = num(features.style_front_rate);
    const cr = num(features.style_closer_rate);
    if (fr !== null || cr !== null) {
      lines.push(`脚質内訳: 逃げ${pct(fr)} / 差し${pct(cr)}`);
    }

    // 条件(競馬場×馬場×距離)の脚質傾向バイアス
    const advEntries = [
      ["逃げ", num(features.condition_style_front_advantage)],
      ["中団", num(features.condition_style_middle_advantage)],
      ["差し", num(features.condition_style_closer_advantage)],
    ].filter(([, v]) => v !== null);
    if (advEntries.length) {
      const fmt = ([k, v]) => `${k}${v >= 0 ? "+" : ""}${v.toFixed(2)}`;
      const sorted = [...advEntries].sort((a, b) => b[1] - a[1]);
      lines.push(`条件の脚質傾向: ${sorted.map(fmt).join(" / ")}`);
    }
    const domAdv = num(features.dominant_style_condition_advantage);
    if (domAdv !== null) {
      lines.push(
        `この脚質の条件適性: ${domAdv >= 0 ? "+" : ""}${domAdv.toFixed(3)}`,
      );
    }

    // フィールドの脚質分布
    const ff = num(features.field_style_front_pct);
    const fm = num(features.field_style_middle_pct);
    const fc = num(features.field_style_closer_pct);
    if (ff !== null || fc !== null) {
      lines.push(
        `フィールド脚質: 逃げ${pct(ff)} / 中団${pct(fm)} / 差し${pct(fc)}`,
      );
    }
    if (features.is_lone_style_front === 1) lines.push("唯一の逃げ馬");
    if (features.is_lone_style_closer === 1) lines.push("唯一の差し馬");

    // 枠の条件適性(競馬場×馬場×距離×枠位置)
    const gateAdv = num(features.course_gate_group_advantage);
    if (gateAdv !== null && Math.abs(gateAdv) >= 0.02) {
      lines.push(
        `枠の条件適性: ${gateAdv >= 0 ? "+" : ""}${gateAdv.toFixed(3)}`,
      );
    }
    return lines;
  }

  // AI予想関数
  function aiPredict(forceBacktest = false) {
    const activeButton = forceBacktest ? $("#aiBacktest") : $("#aiPredict");
    activeButton.val(forceBacktest ? "過去検証中..." : "AI予想中...");

    // レース日付を取得（タイトルから）
    const title = $("title").text();
    const raceDateMatch = title.match(
      /(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日/,
    );
    if (!raceDateMatch) {
      alert("レース日付を取得できませんでした");
      activeButton.val(forceBacktest ? "過去検証" : "AI予想");
      return;
    }
    const [, year, month, day] = raceDateMatch;
    const parsedRaceDate = new Date(
      Date.UTC(Number(year), Number(month) - 1, Number(day)),
    );
    if (
      parsedRaceDate.getUTCFullYear() !== Number(year) ||
      parsedRaceDate.getUTCMonth() !== Number(month) - 1 ||
      parsedRaceDate.getUTCDate() !== Number(day)
    ) {
      alert("レース日付を正しく読み取れませんでした");
      activeButton.val(forceBacktest ? "過去検証" : "AI予想");
      return;
    }
    const raceDate = `${year}/${month.padStart(2, "0")}/${day.padStart(2, "0")}`;
    console.info("AI予想対象日:", raceDate);
    const now = new Date();
    const today = [
      now.getFullYear(),
      String(now.getMonth() + 1).padStart(2, "0"),
      String(now.getDate()).padStart(2, "0"),
    ].join("/");
    const isHistoricalRace = forceBacktest || raceDate < today;
    const raceId = new URL(window.location.href).searchParams.get("race_id");
    if (isHistoricalRace && !/^\d{12}$/.test(raceId || "")) {
      alert("過去レースの検証に必要なレースIDを取得できませんでした");
      activeButton.val(forceBacktest ? "過去検証" : "AI予想");
      return;
    }

    // 出走馬のhorse_idを取得（リンクから直接取得）
    const horseIds = [];
    const horseGates = [];
    const horseWeights = [];
    const horseLinks = [];

    $(".HorseName")
      .find("a")
      .each(function () {
        const href = $(this).attr("href");
        if (href) {
          // URLからhorse_idを抽出（例: /horse/2023104876 -> 2023104876）
          const match = href.match(/horse\/([A-Za-z0-9\-]+)/);
          if (match) {
            horseIds.push(match[1]);
            const row = $(this).closest("tr");
            const gateText = row
              .find('td[class*="Waku"]')
              .first()
              .text()
              .trim();
            horseGates.push(/^[1-8]$/.test(gateText) ? parseInt(gateText, 10) : null);
            // td.Weight: "456<small>(0)</small>" → 456
            const weightText = row.find("td.Weight").first().text().trim();
            const weightMatch = weightText.match(/(\d+)/);
            horseWeights.push(weightMatch ? parseInt(weightMatch[1], 10) : null);
            horseLinks.push(href);
          }
        }
      });

    if (horseIds.length === 0) {
      alert("出走馬が見つかりません");
      activeButton.val(forceBacktest ? "過去検証" : "AI予想");
      return;
    }

    // 出馬表から距離、馬場、競馬場を取得
    const raceData = $(".RaceData01").text();
    let raceDistance = null;
    let raceSurface = null;
    const raceCourse = $(".RaceData02").find("span").eq(1).text().trim();

    // 距離を抽出（例：芝1400m -> 1400）
    const distanceMatch = raceData.match(/(\d+)m/);
    if (distanceMatch) {
      raceDistance = parseInt(distanceMatch[1]);
    }

    // 馬場を抽出（芝・ダート）
    if (raceData.includes("芝")) {
      raceSurface = "芝";
    } else if (raceData.includes("ダ")) {
      raceSurface = "ダート";
    }

    const supportedCourses = [
      "東京",
      "中山",
      "京都",
      "阪神",
      "新潟",
      "中京",
      "札幌",
      "函館",
      "福島",
      "小倉",
    ];
    if (
      !raceDistance ||
      !raceSurface ||
      !supportedCourses.includes(raceCourse)
    ) {
      alert("レース条件（競馬場・芝/ダート・距離）を取得できませんでした");
      activeButton.val(forceBacktest ? "過去検証" : "AI予想");
      return;
    }

    // レース名は.RaceNameのみ使う(title連結は余計な文字列を含み正規化を壊す)
    const raceName = $(".RaceName").first().text().trim();
    const gradeTypeClass =
      $(".RaceName .Icon_GradeType").first().attr("class") || "";
    const gradeTypeMatch = gradeTypeClass.match(/\bIcon_GradeType([123])\b/);
    const gradeTypeRank = gradeTypeMatch
      ? { 1: 9, 2: 8, 3: 7 }[gradeTypeMatch[1]]
      : null;
    // クラス判定はRaceData02(「２勝クラス」等の条件表記)を優先。
    // .RaceNameは「志摩特別」のようにクラス表記を含まない。
    // 全角数字は半角に正規化してからraceRankと照合する。
    const classText = `${$(".RaceData02").first().text()} ${raceName} ${$("title").text()}`
      .replace(/[０-９]/g, (d) => String.fromCharCode(d.charCodeAt(0) - 0xfee0));
    const matchedRaceRank = gradeTypeRank !== null
      ? [null, gradeTypeRank]
      : raceRank.find(([name]) => classText.includes(name));
    if (!matchedRaceRank) {
      alert("レースクラスを取得できませんでした");
      activeButton.val(forceBacktest ? "過去検証" : "AI予想");
      return;
    }

    // Historical races use a model trained only on races before that date.
    $.ajax({
      url: isHistoricalRace
        ? "http://127.0.0.1:5000/backtest/run_v2"
        : "http://127.0.0.1:5000/predict_v2",
      method: "POST",
      contentType: "application/json",
      data: JSON.stringify(
        isHistoricalRace
          ? {
              race_id: raceId,
              target_race: {
                race_date: raceDate,
                course: raceCourse,
                surface: raceSurface,
                distance: raceDistance,
                race_class: matchedRaceRank[1],
                field_size: horseIds.length,
                horses: horseIds.map((horseId, index) => ({
                  horse_id: horseId,
                  gate: horseGates[index],
                })),
              },
            }
          : {
              horse_ids: horseIds,
              race_date: raceDate,
              race_distance: raceDistance,
              race_surface: raceSurface,
              race_course: raceCourse,
              race_class: matchedRaceRank[1],
              race_id: raceId,
              race_name: raceName,
              horse_gates: horseGates,
              horse_weights: horseWeights,
              field_size: horseIds.length,
            },
      ),
      success: function (response) {
        // 確率を出馬表に表示
        displayPredictions(
          response.predictions,
          horseLinks,
          response.prediction_mode === "backtest" || isHistoricalRace
            ? "backtest"
            : "live",
          response.division,
        );
        activeButton.val(forceBacktest ? "過去検証" : "AI予想");
        if (kaisekiPickupPending) {
          kaisekiPickupPending = false;
          showAiPickupPopup();
        }
      },
      error: function (xhr, status, error) {
        console.error("AI予想エラー:", error);
        alert("AI予想エラー: " + (xhr.responseJSON?.error || error));
        activeButton.val(forceBacktest ? "過去検証" : "AI予想");
      },
    });
  }

  function displayPaceForecast(predictions, table) {
    $(".kaiseki-pace-forecast").remove();
    if (!table.length) return;

    const counts = [0, 0, 0, 0];
    let fieldSize = 0;
    let classified = 0;
    predictions.forEach((prediction) => {
      if (prediction.excluded || prediction.error) return;
      fieldSize++;
      const style = prediction.features?.style_dominant_detailed_group;
      if (Number.isInteger(style) && style >= 0 && style < counts.length) {
        counts[style]++;
        classified++;
      }
    });

    const summary = $("<div>", {
      class: "kaiseki-pace-forecast",
      role: "status",
    }).css({
      margin: "8px 0",
      padding: "8px 12px",
      border: "1px solid #c9d8e8",
      borderRadius: "4px",
      backgroundColor: "#f5f9fc",
      color: "#333",
      lineHeight: "1.6",
    });
    summary.append(
      $("<strong>").text("展開目安（近走の脚質傾向）"),
      $("<div>").text(
        `逃げ傾向 ${counts[0]}頭 / 先行傾向 ${counts[1]}頭 / 中団型 ${counts[2]}頭 / 差し・追込型 ${counts[3]}頭（脚質判定 ${classified}/${fieldSize}頭）`,
      ),
    );

    let outlook = "脚質データが少ないため、展開傾向は判定保留です。";
    if (classified >= 3 && classified / Math.max(fieldSize, 1) >= 0.5) {
      if (counts[0] >= 2) {
        outlook = "逃げ傾向の馬が複数。主導権争いが激しくなる可能性に注意。";
      } else if (counts[0] === 1 && counts[1] >= 3) {
        outlook = "逃げ傾向は1頭で先行型も多め。単騎で行けるかが展開の鍵。";
      } else if (counts[0] === 1) {
        outlook = "逃げ傾向は1頭。単騎で運べれば前残りになる可能性に注意。";
      } else if (counts[1] >= 3) {
        outlook = "明確な逃げ傾向は少なく、先行勢が主導権を取るか注目です。";
      } else {
        outlook = "逃げ傾向が少なく、隊列が落ち着く可能性があります。";
      }
    }
    summary.append(
      $("<div>").text(outlook),
      $("<small>").text("※脚質構成からの目安です。実際のペースや位置取りを保証するものではありません。"),
    );
    table.before(summary);
  }

  let sortOrder = null;

  function displayPredictions(predictions, horseLinks, predictionMode = "live", division = null) {
    lastPredictions = predictions;
    // 穴馬判定: 単勝オッズ10倍以上。オッズ未公開時はavg_popularity>=6で代替。
    const oddsByHorse = {};
    $(".HorseName").find("a").each(function () {
      const href = $(this).attr("href") || "";
      const m = href.match(/horse\/([A-Za-z0-9\-]+)/);
      if (!m) return;
      const oddsText = $(this)
        .closest("tr")
        .find("td.Txt_R.Popular")
        .first()
        .text()
        .trim();
      oddsByHorse[m[1]] = /^\d+(?:\.\d+)?$/.test(oddsText)
        ? parseFloat(oddsText)
        : null;
    });
    const isLongshot = (pred) => {
      const odds = oddsByHorse[pred.horse_id];
      if (odds !== null && odds !== undefined) return odds >= 10;
      const ap = pred.features?.avg_popularity;
      return typeof ap === "number" && ap >= 6;
    };
    const mainScore = (p) =>
      typeof p.longshot_score === "number"
        ? p.longshot_score
        : division === "gi"
          ? sortScoreMap[p.horse_id] ?? 0
          : p.probability_top3 ?? p.probability ?? 0;
    const longshotRank = {};
    predictions
      .filter((p) => !p.excluded && !p.error && isLongshot(p))
      .sort((a, b) => mainScore(b) - mainScore(a))
      .forEach((p, i) => (longshotRank[p.horse_id] = i + 1));

    // ヘッダーに「俺指数」「穴指数」カラムを追加
    const table = $(".Shutuba_Table");
    if (table.length > 0) {
      displayPaceForecast(predictions, table);
      const headerRow = table.find("tr").first();
      const modeLabel = predictionMode === "backtest" ? "（過去検証）" : "";
      const mkHeader = (cls, label) => `
        <th class="${cls}" style="cursor: pointer;">
          <div class="tablesorter-header-inner">
            <div class="Inner_Shutuba">
              <span class="HorseName">${label}</span>
              <span class="sort_icon" style="display: block;">
                <i class="fas fa-sort"></i>
              </span>
            </div>
          </div>
        </th>
      `;
      headerRow.append(mkHeader("my-index-header", `俺指数${modeLabel}`));
      headerRow.append(mkHeader("ana-index-header", "穴指数"));
      headerRow.append(mkHeader("win-rate-header", "勝率"));

      headerRow.find(".my-index-header").on("click", function () {
        sortTableByIndex(table, "main");
      });
      headerRow.find(".ana-index-header").on("click", function () {
        sortTableByIndex(table, "ana");
      });
      headerRow.find(".win-rate-header").on("click", function () {
        sortTableByIndex(table, "win");
      });
    }

    // horse_idから予測値へのマップを作成
    const predictionMap = {};
    predictions.forEach(function (pred) {
      predictionMap[pred.horse_id] = pred;
    });

    // 各馬の確率を表示
    horseLinks.forEach(function (href) {
      // horse_idを抽出
      const horseId = href
        .replace("https://db.netkeiba.com/horse/", "")
        .replace("/", "");

      const prediction = predictionMap[horseId];
      if (prediction !== undefined) {
        const hasError = Boolean(prediction.error);
        const isExcluded = Boolean(prediction.excluded);
        const probability = prediction.probability_top3 ?? prediction.probability;
        const winProbability = prediction.probability_win;
        const displayValue = isExcluded || hasError
          ? "予測エラー"
          : `${(probability * 100).toFixed(1)}%`;
        const titleText =
          typeof winProbability === "number"
            ? `3着内:${(probability * 100).toFixed(1)}% / 勝利:${(winProbability * 100).toFixed(1)}%`
            : "";
        const raceInfo = getRaceInfo();
        const patterns = matchRunPatterns(prediction.features, raceInfo);
        const patternMark =
          !hasError && !isExcluded && patterns.good.length > 0 ? "★" : "";

        // 該当する馬の行を探す
        $(".HorseName")
          .find("a")
          .each(function () {
            if ($(this).attr("href") === href) {
              // 馬の行の一番右のセルに指数を追加
              const row = $(this).closest("tr");
              // featuresを取得
              // 指数セルを追加
              const sortValue = hasError || isExcluded ? 0 : probability;
              const anaRank = longshotRank[horseId];
              row.append(
                `<td class="my-index-cell" data-value="${hasError || isExcluded ? 0 : probability}" data-sort="${sortValue}" style="text-align: center; font-weight: bold; color: ${hasError || isExcluded ? "#777" : "red"}; cursor: pointer;"${hasError || isExcluded ? ' title="クリックして理由を確認"' : titleText ? ` title="${titleText}"` : ""}>${displayValue}${patternMark}</td>`,
              );
              row.append(
                `<td class="ana-index-cell" data-ana-sort="${anaRank ? -anaRank : -1e9}" style="text-align: center; font-weight: bold; color: ${anaRank ? "#d2691e" : "#bbb"};"${anaRank ? ' title="穴馬内での指数順位"' : ""}>${anaRank ?? "―"}</td>`,
              );
              // 勝率カラム（ポップアップと同じ probability_win を優先表示）
              const winRate = prediction.probability_win ?? prediction.features?.overall_win_rate ?? null;
              const winRateDisplay = winRate !== null ? `${(winRate * 100).toFixed(1)}%` : "―";
              row.append(
                `<td class="win-rate-cell" data-win-sort="${winRate ?? -1}" style="text-align: center; color: #333;">${winRateDisplay}</td>`,
              );
            }
          });
      }
    });

    // テーブル全体にクリックイベントを設定（イベントデリゲーション）
    table.off('click', '.my-index-cell').on('click', '.my-index-cell', function() {
      const probability = $(this).data('value');
      const row = $(this).closest('tr');
      const horseLink = row.find('.HorseName a');
      const href = horseLink.attr('href');
      const horseId = href.replace('https://db.netkeiba.com/horse/', '').replace('/', '');

      const prediction = predictions.find(p => p.horse_id === horseId);
      const features = prediction?.features;

      if (prediction?.excluded) {
        alert(`【${horseId}】\n${prediction.error || "予測対象外です。"}`);
        return;
      }

      let featureText = `【${horseId} の特徴量】\n確率: ${(probability * 100).toFixed(1)}%\n`;
      if (prediction?.error) {
        featureText = `【${horseId} の予測エラー】\n${prediction.error}`;
      } else if (features) {
        const raceInfo = getRaceInfo();
        const patterns = matchRunPatterns(features, raceInfo);
        if (patterns.good.length || patterns.warn.length) {
          featureText += `\n好走: ${patterns.good.join(" / ") || "なし"}\n注意: ${patterns.warn.join(" / ") || "なし"}\n`;
        }
        if (patterns.good.includes("同じ遷移で好走経験")) {
          featureText += `\n今回の遷移: ${features.course_transition_current_str || "不明"}\n同じ遷移の実績: ${features.course_transition_str || "なし"}\n`;
        }
        const styleLines = describeStyleContext(features);
        if (styleLines.length) {
          featureText += `\n${styleLines.join("\n")}\n`;
        }
        featureText += "\n";
        const displayOnlyKeys = new Set([
          "course_switch_events_str",
          "course_transition_str",
          "course_transition_current_str",
        ]);
        for (const [key, value] of Object.entries(features)) {
          if (displayOnlyKeys.has(key)) continue;
          featureText += `${key}: ${value}\n`;
        }
      } else {
        featureText += '特徴量がありません';
      }
      alert(featureText);
    });
  }

  function sortTableByIndex(table, mode = "main", forceOrder = null) {
    // ソート順を切り替え（forceOrderが指定された場合はその順を固定）
    if (forceOrder !== null) {
      sortOrder = forceOrder;
    } else if (sortOrder === null) {
      // 初回ソートは降順
      sortOrder = "desc";
    } else {
      sortOrder = sortOrder === "desc" ? "asc" : "desc";
    }

    let cellClass, headerClass;
    if (mode === "ana") {
      cellClass = ".ana-index-cell";
      headerClass = ".ana-index-header";
    } else if (mode === "win") {
      cellClass = ".win-rate-cell";
      headerClass = ".win-rate-header";
    } else {
      cellClass = ".my-index-cell";
      headerClass = ".my-index-header";
    }

    // アイコンを更新
    const icon = table.find(`${headerClass} .sort_icon i`);
    icon.removeClass("fa-sort fa-sort-down fa-sort-up");
    icon.addClass(sortOrder === "desc" ? "fa-sort-down" : "fa-sort-up");

    // 行を取得（ヘッダーを除外）- ネストテーブル対策で直接子のみ
    const tbody = table.children("tbody").first();
    let rows;
    if (tbody.length) {
      // tbody にはヘッダーがないので slice(1) 不要
      rows = tbody.children("tr").toArray();
    } else {
      rows = table.children("tr").slice(1).toArray();
    }

    // 値でソート
    rows.sort(function (a, b) {
      const cellA = $(a).find(cellClass);
      const cellB = $(b).find(cellClass);
      let rawA, rawB;
      if (mode === "ana") {
        rawA = cellA.attr("data-ana-sort");
        rawB = cellB.attr("data-ana-sort");
      } else if (mode === "win") {
        rawA = cellA.attr("data-win-sort");
        rawB = cellB.attr("data-win-sort");
      } else {
        rawA = cellA.attr("data-sort") ?? cellA.attr("data-value");
        rawB = cellB.attr("data-sort") ?? cellB.attr("data-value");
      }
      const valA = parseFloat(rawA) || 0;
      const valB = parseFloat(rawB) || 0;

      if (sortOrder === "desc") {
        return valB - valA;
      } else {
        return valA - valB;
      }
    });

    // テーブルに行を再追加
    if (tbody.length) {
      tbody.children("tr").slice(1).remove();
      rows.forEach(function (row) {
        tbody.append(row);
      });
    } else {
      table.children("tr").slice(1).remove();
      rows.forEach(function (row) {
        table.append(row);
      });
    }
  }

  function doKaiseki(horseData, a, firstBlinkers, targetCourse, targetDistance, targetSurface) {
    const raceHistory = horseData.race_history || [];
    const raceDate = getRaceDate();
    const banushiUrl = horseData.banushi;

    a.find("td").remove();
    a.find("img").remove();

    if (raceHistory.length == 0) {
      addMark(a, txtHatsu, colHatsu);
      if (banushiUrl) {
        const mark = $("<img></img>", { src: banushiUrl }).css({
          display: "inline-block",
          width: "16px",
          margin: "-1px 0",
          "margin-right": "8px",
        });
        a.prepend(mark);
      }
      return false;
    }

    const flags = analyzeRaceData(raceHistory, raceDate, targetCourse, targetDistance, targetSurface);
    addMarks(a, flags, firstBlinkers);

    if (banushiUrl) {
      const mark = $("<img></img>", { src: banushiUrl }).css({
        display: "inline-block",
        width: "16px",
        margin: "-1px 0",
        "margin-right": "8px",
      });
      a.prepend(mark);
    }
  }
})(jQuery);
