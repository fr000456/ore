// ==UserScript==
// @name keikou
// @namespace    http://tampermonkey.net/
// @version      0.1
// @updateURL   https://raw.githubusercontent.com/fr000456/ore/main/keikou.js
// @downloadURL https://raw.githubusercontent.com/fr000456/ore/main/keikou.js
// @include https://db.netkeiba.com/?pid=race_list*
// @include https://db.netkeiba.com/race/list*
// @run-at       document-idle
// @grant       GM.xmlHttpRequest
// @connect     localhost
// @connect     127.0.0.1
// @require https://code.jquery.com/jquery-3.6.0.min.js
// @require https://cdnjs.cloudflare.com/ajax/libs/jquery.tablesorter/2.31.3/js/jquery.tablesorter.min.js
// @require https://raw.githubusercontent.com/fr000456/ore/main/common.js?v=8
// @require https://raw.githubusercontent.com/fr000456/ore/main/const.js?v=1
// ==/UserScript==

(function ($) {
  function init() {
    //ボタン、テーブル追加
    addHtml();
    //イベント追加
    bindFunc();
  }

  function addHtml() {
    var keikouUl = $("<ul></ul>", {
      id: "keikouUl",
      class: "search_result_box",
    });
    $(".search_result_box").append(keikouUl);
    //血統ボタン
    keikouUl.append('<li><input type="button" value="血統" id="kettou"></li>');
    //枠順ボタン
    keikouUl.append('<li><input type="button" value="枠順" id="wakujun"></li>');
    //前走レースボタン
    keikouUl.append(
      '<li><input type="button" value="前走レース" id="zensou"></li>',
    );
    //前走距離ボタン
    keikouUl.append(
      '<li><input type="button" value="前走距離" id="kyori"></li>',
    );

    var resultTbl = $("<table></table>", {
      id: "resultTbl",
      class: "nk_tb_common race_table_01",
    });

    // 横並び用のコンテナ div を作成
    const $group = $(
      '<div class="checkbox-group" style="display: flex; gap: 15px; margin: 10px 0;"></div>',
    );

    // チェックボックスの項目を配列で定義
    const items = [
      { label: "１着", value: "1" },
      { label: "２着", value: "2" },
      { label: "３着", value: "3" },
      { label: "着外", value: "4" },
    ];

    // 各チェックボックスを作成して追加
    items.forEach((item) => {
      const $checkbox = $(`
      <label style="display: flex; align-items: center; gap: 5px;">
        <input type="checkbox" name="options" value="${item.value}">
        ${item.label}
      </label>
    `);
      $group.append($checkbox);
    });
    keikouUl.append($group);
    keikouUl.append(resultTbl);
  }

  function bindFunc() {
    $("#kettou").bind("click", function () {
      kaiseki(kettouTyakujunSum);
    });
    $("#wakujun").bind("click", function () {
      kaiseki(wakujunFunc, "cancel");
    });
    $("#zensou").bind("click", function () {
      kaiseki(zensouTyakujunSum);
    });
    $("#kyori").bind("click", function () {
      kaiseki(kyoriTyakujunSum);
    });
  }

  async function kaiseki(func, cancel) {
    $("#resultTbl tbody").empty();
    const promises = [];

    // レースリンクを取得
    const raceLinks = $(".race_table_01 a").get();

    for (const el of raceLinks) {
      const raceUrl = $(el).attr("href");

      // raceUrlがundefinedの場合はスキップ
      if (!raceUrl) {
        continue;
      }

      if (
        raceUrl.indexOf("/race/") == -1 ||
        raceUrl.indexOf("/sum/") != -1 ||
        raceUrl.indexOf("/movie/") != -1 ||
        raceUrl.indexOf("/list/") != -1 ||
        raceUrl.indexOf("movie.html") != -1 ||
        raceUrl.indexOf("#") != -1  // アンカーリンクを除外
      ) {
        continue;
      }

      // レース解析をPromise化してpush
      const p = (async () => {
        // race_idをURLから抽出
        const raceId = (
          raceUrl.match(/\/race\/((?:\d{12}|\d{4}H\d{7}))/) ||
          raceUrl.match(/race_id=((?:\d{12}|\d{4}H\d{7}))/) ||
          []
        )[1];
        if (!raceId) {
          return;
        }

        // DBから出走馬一覧を取得（結果テーブル順）
        let entries;
        try {
          const res = await fetch(`http://localhost:5000/race_entries/${raceId}`);
          if (!res.ok) {
            return;
          }
          entries = await res.json();
        } catch (e) {
          console.error("race_entries fetch error:", raceUrl, e);
          return;
        }
        if (!Array.isArray(entries) || entries.length === 0) {
          return;
        }

        if (cancel) {
          func(entries);
          return;
        }

        // 馬IDを持つ出走馬を着順順に並列処理
        const horsePromises = [];
        let index = 0;
        for (const entry of entries) {
          const horseId = entry.horse_id;
          if (!horseId) {
            continue;
          }
          const i = index++;
          horsePromises.push(
            (async () => {
              const html = await getHtmlFromMap(horseId);
              setIndex(html);
              func(html, raceId, i);
            })(),
          );
        }
        await Promise.all(horsePromises);
        console.log("全馬解析完了:", raceUrl);
      })();

      promises.push(p); // ← ここで外側の配列に追加
    }

    // 全レースの解析完了を待つ
    await Promise.all(promises).catch((error) => {
      console.error("解析エラー:", error);
      alert("解析エラーが発生しました: " + error);
      throw error;
    });

    // テーブル描画
    console.log("解析終わり");
    alert("解析終わり");

    // tablesorter更新
    if ($("#resultTbl").hasClass("hasTablesorter")) {
      $("#resultTbl").trigger("update");
    }

    // サイズ確認
    estimateIndexedDBSize("MyCacheDB_v2", "cache").then((size) => {
      console.log("IndexedDB size (bytes):", size);
    });
  }

  const zensouTyakujunSum = function (html, raceNo, index) {
    const $div = $("<div>").html(html);
    const raceTd = $div
      .find("#data")
      .find("tbody")
      .find("tr")
      .find("td")
      .find("a")
      .filter(function() {
        return $(this).attr("href") && $(this).attr("href").indexOf(raceNo) !== -1;
      })
      .parent()
      .parent()
      .next();

    if (raceTd.length > 0) {
      const race = raceTd.find("td").eq(4).text();
      const tyakujun = Number(raceTd.find("td").eq(11).text());
      let shouldFetch = false;
      $('input[name="options"]:checked').each(function () {
        const val = $(this).val();
        if (val === "4") {
          if (tyakujun > 3) {
            shouldFetch = true;
            return false;
          }
        } else if (Number(val) === tyakujun) {
          shouldFetch = true;
            return false;
        }
      });
      if (shouldFetch && race) {
        const raceName = race.indexOf("(") !== -1 ? race.slice(0, race.indexOf("(")) : race;
        makeResultTbl(raceName, index);
      }
    }
  };

  const kyoriTyakujunSum = function (html, raceNo, index) {
    const $div = $("<div>").html(html);
    const raceTd = $div
      .find("#data")
      .find("tbody")
      .find("tr")
      .find("td")
      .find("a")
      .filter(function() {
        return $(this).attr("href") && $(this).attr("href").indexOf(raceNo) !== -1;
      })
      .parent()
      .parent()
      .next();

    if (raceTd.length > 0) {
      const kyori = raceTd.find("td").eq(14).text();
      const tyakujun = Number(raceTd.find("td").eq(11).text());
      let shouldFetch = false;
      $('input[name="options"]:checked').each(function () {
        const val = $(this).val();
        if (val === "4") {
          if (tyakujun > 3) {
            shouldFetch = true;
            return false;
          }
        } else if (Number(val) === tyakujun) {
          shouldFetch = true;
          return false;
        }
      });
      if (shouldFetch) {
        makeResultTbl(kyori, index);
      }
    }
  };

  const kettouTyakujunSum = function (html, a, index) {
    const $div = $("<div>").html(html);
    const sire = $div
      .find("#kettou")
      .find(".blood_table")
      .find("a")
      .first()
      .attr("title");
    makeResultTbl(sire, index);
  };

  const wakujunFunc = function (entries) {
    entries.forEach(function (entry, index) {
      if (!entry || entry.horse_number == null) {
        return;
      }
      makeResultTbl(String(entry.horse_number), index);
    });
  };

  function makeResultTbl(key, value) {
    if (!key) {
      return;
    }

    // 特殊文字を含むIDのエスケープ
    const escapedKey = key.replace(/[!"#$%&'()*+,.\/:;<=>?@[\\\]^`{|}~]/g, "\\$&");

    //ヘッダー
    if ($("#resultTbl").find("tr").length == 0) {
      var tblHd = $("<thead></thead>");
      var tblTr = $("<tr></tr>");
      tblHd.append(tblTr);
      tblTr.append($("<th></th>"));
      tblTr.append($("<th></th>").text("1着"));
      tblTr.append($("<th></th>").text("2着"));
      tblTr.append($("<th></th>").text("3着"));
      tblTr.append($("<th></th>").text("着外"));
      tblTr.append($("<th></th>").text("勝率"));
      tblTr.append($("<th></th>").text("連対率"));
      tblTr.append($("<th></th>").text("複勝率"));
      $("#resultTbl").append(tblHd);
    }

    // tbodyがなければ追加
    if ($("#resultTbl tbody").length === 0) {
      $("#resultTbl").append("<tbody></tbody>");
      // tablesorter初期化
      if (!$("#resultTbl").hasClass("hasTablesorter")) {
        $("#resultTbl").tablesorter();
        $("#resultTbl").addClass("hasTablesorter");
      }
    }

    var tr = $("<tr></tr>");
    if (!$("#resultTbl").find("#" + escapedKey).length) {
      tr = tr.attr("id", escapedKey);
      $("#resultTbl tbody").append(tr);
      var tdKey = $("<td></td>");
      tdKey.text(key);
      var td1 = $("<td></td>");
      td1.text("0");
      td1.attr("id", "1tyaku");
      var td2 = $("<td></td>");
      td2.text("0");
      td2.attr("id", "2tyaku");
      var td3 = $("<td></td>");
      td3.text("0");
      td3.attr("id", "3tyaku");
      var td4 = $("<td></td>");
      td4.text("0");
      td4.attr("id", "4tyaku");

      var tdWin = $("<td></td>");
      tdWin.text("0.00");
      tdWin.attr("id", "win");
      var tdRen = $("<td></td>");
      tdRen.text("0.00");
      tdRen.attr("id", "ren");
      var tdFuku = $("<td></td>");
      tdFuku.text("0.00");
      tdFuku.attr("id", "fuku");

      tr.append(tdKey);
      tr.append(td1);
      tr.append(td2);
      tr.append(td3);
      tr.append(td4);
      tr.append(tdWin);
      tr.append(tdRen);
      tr.append(tdFuku);
    } else {
      tr = $("#resultTbl").find("#" + escapedKey);
    }

    var kaisu;
    var win;
    var ren;
    var fuku;
    if (value == 0) {
      kaisu = Number(tr.find("#1tyaku").text());
      tr.find("#1tyaku").text(kaisu + 1);
    } else if (value == 1) {
      kaisu = Number(tr.find("#2tyaku").text());
      tr.find("#2tyaku").text(kaisu + 1);
    } else if (value == 2) {
      kaisu = Number(tr.find("#3tyaku").text());
      tr.find("#3tyaku").text(kaisu + 1);
    } else {
      kaisu = Number(tr.find("#4tyaku").text());
      tr.find("#4tyaku").text(kaisu + 1);
    }

    var total =
      Number(tr.find("#1tyaku").text()) +
      Number(tr.find("#2tyaku").text()) +
      Number(tr.find("#3tyaku").text()) +
      Number(tr.find("#4tyaku").text());
    win = (Number(tr.find("#1tyaku").text()) / total).toFixed(2);
    tr.find("#win").text(win);
    ren = (
      (Number(tr.find("#1tyaku").text()) + Number(tr.find("#2tyaku").text())) /
      total
    ).toFixed(2);
    tr.find("#ren").text(ren);
    fuku = (
      (Number(tr.find("#1tyaku").text()) +
        Number(tr.find("#2tyaku").text()) +
        Number(tr.find("#3tyaku").text())) /
      total
    ).toFixed(2);
    tr.find("#fuku").text(fuku);
  }

  (function () {
    "use strict";
    try {
      init();
    } catch (error) {
      console.log(error);
    }
  })();
})(jQuery);
