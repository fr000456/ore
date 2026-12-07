// --- スリープ関数 ---
function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// --- ランダムスリープ関数 (0.1〜0.5秒ランダム待機) ---
function randomSleep(minMs = 100, maxMs = 500) {
  const ms = Math.random() * (maxMs - minMs) + minMs;
  return sleep(ms);
}

// --- トークン制限用変数 ---
const MAX_TOKENS = 10; // 最大同時リクエスト許容量
const REFILL_INTERVAL = 1000; // 1秒ごとにトークン補充
const REFILL_AMOUNT = 1; // 1回に補充するトークン数
let tokens = MAX_TOKENS;

// --- トークン補充タイマー ---
setInterval(() => {
  tokens = Math.min(tokens + REFILL_AMOUNT, MAX_TOKENS);
}, REFILL_INTERVAL);

async function waitForToken() {
  while (tokens <= 0) {
    console.log("No tokens, waiting...");
    await sleep(100 + Math.random() * 200);
  }
}

async function ajax(linkUrl) {
  const cached = await getFromCache(linkUrl);
  if (cached) {
    console.log(linkUrl + ":IndexedDB cache hit");
    return $(cached.data);
  }

  await waitForToken();
  tokens--;
  await randomSleep(100, 500);

  return new Promise((resolve, reject) => {
    $.ajax({
      url: linkUrl,
      dataType: "html",
      success: (html) => {
        const horseData = getHorseData(html);
        const htmlString = horseData[0].outerHTML;

        saveToCache(linkUrl, htmlString)
          .then(() => {
            resolve($(htmlString));
          })
          .catch((err) => {
            console.error("❌ saveToCache() でエラー", err);
            resolve($(htmlString)); // 保存できなくても処理は継続する場合
          });
      },
      error: (err) => {
        reject(err);
      },
    });
  });
}

function getHorseData(html) {
  if (!html) {
    return;
  }
  const $html = $("<div>").html(html);
  //レースタイトル
  const hinbaDiv = $("<div>", { id: "hinba" }).append(
    $html.find(".mainrace_data"),
  );
  //ラップ
  const lapDiv = $("<div>", { id: "lap" }).append(
    $html.find(".race_lap_cell").eq(0),
  );
  //プロフィール
  const profDiv = $("<div>", { id: "prof" }).append(
    $html.find(".db_prof_table"),
  );
  //血統URL
  const kettouUrlDiv = $("<div>", { id: "kettouUrl" }).append(
    $html
      .find("#db_main_box")
      .find(".db_head_regist")
      .find('a:contains("血統")')
      .attr("href"),
  );
  //血統
  const kettouDiv = $("<div>", { id: "kettou" }).append(
    $html.find(".blood_table"),
  );
  //レース結果
  const receResultDiv = $("<div>", { id: "raceResult" }).append(
    $html.find(".race_table_01"),
  );
  //成績
  const dataDiv = $("<div>", { id: "data" }).append(
    $html.find(".db_h_race_results"),
  );

  return $("<div>", { id: "horse_wrapper" }).append(
    hinbaDiv,
    lapDiv,
    profDiv,
    kettouUrlDiv,
    kettouDiv,
    receResultDiv,
    dataDiv,
  );
}

// horseHtmlCache を親ページで保持
const horseHtmlCache = {};

// 子タブからキャッシュ更新メッセージを受信
window.addEventListener("message", (e) => {
  const data = e.data;
  if (data?.type === "updateHorseCache") {
    const { horseId, html } = data;
    horseHtmlCache[horseId] = html;
    console.log(`📝 [${horseId}] 親ページキャッシュ更新完了`);
  }
});

// 1頭ずつDBからHTMLを取得
async function getHtmlFromMap(horseId) {
  if (horseHtmlCache[horseId]) return horseHtmlCache[horseId];

  return new Promise((resolve) => {
    GM.xmlHttpRequest({
      method: "GET",
      url: `http://localhost:5000/html/${horseId}`,
      onload: (res) => {
        try {
          const data = JSON.parse(res.responseText);
          const html = getHorseData(data.html);
          horseHtmlCache[horseId] = html;
          resolve(html);
        } catch (e) {
          console.error(e);
          resolve(null);
        }
      },
      onerror: (err) => {
        console.error(err);
        resolve(null);
      },
    });
  });
}

// 非同期で「その後」の成績を集計してテーブルに反映する関数
async function changeSonogoFunc(a, index) {
  const href = a.attr("href") || "";
  const raceId = (href.match(/\/race\/(\d{12})\//) || href.match(/race_id=(\d{12})/) || [])[1];

  let counts = [0, 0, 0, 0];
  let staleCount = 0;
  if (raceId) {
    try {
      const res = await fetch(`http://localhost:5000/sonogo/${raceId}`);
      if (res.ok) {
        const data = await res.json();
        if (Array.isArray(data)) {
          counts = data;
        } else if (data.counts) {
          counts = data.counts;
          staleCount = data.stale_count || 0;
        }
      }
    } catch (e) {
      console.error("sonogo fetch error:", e);
    }
  }

  // 結果をテーブルに反映
  const result = $("<td>", { text: getSeisekiTxt(counts) + (staleCount > 0 ? " ⚠️" : "") });
  $(".db_h_race_results tbody tr")
    .eq(index)
    .find("td")
    .eq(eizouIndex)
    .replaceWith(result);
}

function setRaceDate() {
  var dateStr = $(".data_intro").find("p.smalltxt").text().substr(0, 10);
  raceDate = dateStr.replace("年", "/").replace("月", "/").replace("日", "");
}

// 「その後」ボタン押下時に呼ぶ関数
async function sonogo() {
  changeResultTableHd();
  setRaceDate();

  // 馬リンクを全部とる
  const links = $('.race_table_01 a[href*="/horse/"][title]').toArray();

  for (let index = 0; index < links.length; index++) {
    const a = $(links[index]);
    const href = a.attr("href");
    const match = href.match(/horse\/([A-Za-z0-9\-]+)/);
    if (!match) {
      console.warn("馬IDが取れませんでした:", href);
      continue;
    }
    const horseId = match[1].trim();

    // テーブル詳細更新
    await changeResultTableDtl(a, index);

    // DBから「その後」成績を取得して反映
    let seisekiVal = [0, 0, 0, 0];
    try {
      const res = await fetch(
        `http://localhost:5000/sonogo/horse/${horseId}?after=${encodeURIComponent(raceDate)}`,
      );
      if (res.ok) {
        seisekiVal = await res.json();
      }
    } catch (e) {
      console.error("sonogo horse fetch error:", e);
    }
    addSeiseki($("#sonogoTd" + index), seisekiVal);
  }
}

//血統
const kettouFunc = function (html, a, index, all) {
  const kettouUrl = $("<div>").html(html).find("#kettouUrl").text();
  ajax(kettouUrl).then(function (kettouHtml) {
    kettouColorFunc(kettouHtml, a, all);
  });
};

var kettouColorFunc = function (html, a, all) {
  var kettou1Flg = false;
  var kettou2Flg = false;

  var kettou1 = $("#kettou1").val();
  var kettou2 = $("#kettou2").val();
  if (!all) {
    all = $("#kettouAll").prop("checked");
  }

  a.closest("td").css("background", "");
  if (kettou1.length == 0 && kettou2.length == 0) {
    return true;
  }

  var kettouHtml = $(html).find(".blood_table");

  if (all) {
    if (
      kettou1.length > 0 &&
      kettouHtml.find("a:contains(" + kettou1 + ")").length > 0
    ) {
      kettou1Flg = true;
    }
    if (
      kettou2.length > 0 &&
      kettouHtml.find("a:contains(" + kettou2 + ")").length > 0
    ) {
      kettou2Flg = true;
    }
  } else {
    //母系のみ
    if (
      kettou1.length > 0 &&
      kettouHtml.find("tr:gt(15)").find("a:contains(" + kettou1 + ")").length >
        0
    ) {
      kettou1Flg = true;
    }
    if (
      kettou2.length > 0 &&
      kettouHtml.find("tr:gt(15)").find("a:contains(" + kettou2 + ")").length >
        0
    ) {
      kettou2Flg = true;
    }
  }

  if (kettou1Flg) {
    a.closest("td").css("background", kettouColor);
    if (kettou2Flg) {
      a.closest("td").css("background", kettou3Color);
    }
  } else if (kettou2Flg) {
    a.closest("td").css("background", kettou2Color);
  }
};

function addMark(a, txt, col, end) {
  var mark = $("<td></td>", { text: txt }).css("background-color", col);
  if (end) {
    a.append(mark);
  } else {
    a.prepend(mark);
  }
}

function kankaku(date1, date2) {
  var year1 = date1[0];
  var month1 = date1[1];
  var day1 = date1[2];
  var year2 = date2[0];
  var month2 = date2[1];
  var day2 = date2[2];

  return (year1 - year2) * 365 + (month1 - month2) * 30 + (day1 - day2);
}

function addSeiseki(tgt, seiseki) {
  var ritu = Math.round(
    ((seiseki[0] + seiseki[1] + seiseki[2]) /
      (seiseki[0] + seiseki[1] + seiseki[2] + seiseki[3])) *
      100,
  );
  if (ritu >= 80) {
    tgt.text(getSeisekiTxt(seiseki)).addClass(classR1ml);
  } else if (seiseki[0] + seiseki[1] + seiseki[2] == 0 && seiseki[3] > 0) {
    tgt.text(getSeisekiTxt(seiseki)).addClass(classR3ml);
  } else {
    tgt.text(getSeisekiTxt(seiseki)).removeClass();
  }
}

function getSeisekiTxt(seiseki) {
  return (
    "[" +
    seiseki[0] +
    "-" +
    seiseki[1] +
    "-" +
    seiseki[2] +
    "-" +
    seiseki[3] +
    "]"
  );
}

function getSeisekiVal(data, tgtIndex, tgtVal) {
  var result = [0, 0, 0, 0];
  var data = $(data);

  if (tgtVal.length == 0) {
    //全部
    var tgtTr = data.find("td:eq(" + tgtIndex + ")").parent();
    for (var j = 0; j < tgtTr.length; j++) {
      result = getTyakujun(result, tgtTr.eq(j));
    }
  }
  for (var i = 0; i < tgtVal.length; i++) {
    if (tgtVal[i].length == 0) {
      continue;
    }
    var tgtTr = data
      .find("td:eq(" + tgtIndex + "):contains(" + tgtVal[i] + ")")
      .parent();
    for (var j = 0; j < tgtTr.length; j++) {
      result = getTyakujun(result, tgtTr.eq(j));
    }
  }

  return result;
}

function getTyakujun(result, data) {
  //コース違い
  if (
    data.find("td:eq(" + kyoriIndex + "):contains(" + course + ")").length == 0
  ) {
    return result;
  }
  var tyakujun = data.find("td:eq(" + tyakuIndex + ")").text();
  if (tyakujun > 3) {
    tyakujun = 4;
  }
  result[tyakujun - 1]++;

  return result;
}

function isJRA(data) {
  //   var isJRARace = false;
  //   for (var i = 0; i < corseJRA.length; i++){
  //     if ($('.race_head_inner').find('p.smalltxt').text().indexOf(corseJRA[i]) > 0) {
  //       isJRARace = true;
  //     }
  //   }
  //   //地方競馬だったら例外的に対象とする
  //   if (!isJRARace) {
  //     return true;
  //   }
  var corse = data.find("td").eq(corseIndex).text();
  for (var i = 0; i < corseJRA.length; i++) {
    if (corse.indexOf(corseJRA[i]) != -1) {
      return true;
    }
  }
  return false;
}

function getRank(raceName) {
  for (var i = 0; i < raceRank.length; i++) {
    if (raceName.indexOf(raceRank[i][0]) != -1) {
      return raceRank[i][1];
    }
  }
  return 0;
}

function banushi(html, a) {
  var prof = $("<div>").html(html).find(".db_prof_table");
  var imgSrc = prof.find("img").attr("src");

  // banushiをDBに保存
  var horseId = a.attr("href")?.match(/horse\/([A-Za-z0-9\-]+)/)?.[1];
  if (horseId && imgSrc) {
    fetch("http://localhost:5000/save_banushi", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ horse_id: horseId, banushi: imgSrc }),
    }).catch((e) => console.error("banushi保存エラー:", e));
  }

  var mark = $("<img></img>", { src: imgSrc }).css({
    display: "inline-block",
    width: "16px",
    margin: "-1px 0",
    "margin-right": "8px",
  });
  a.prepend(mark);
}

function openDB() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open("MyCacheDB_v2", 1);
    request.onupgradeneeded = (event) => {
      const db = event.target.result;
      if (!db.objectStoreNames.contains("cache")) {
        db.createObjectStore("cache", { keyPath: "key" });
      }
    };
    request.onsuccess = (event) => resolve(event.target.result);
    request.onerror = (event) => reject(event.target.error);
  });
}

async function getFromCache(url) {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction("cache", "readonly");
    const store = tx.objectStore("cache");
    const request = store.get(url);
    request.onsuccess = () => {
      resolve(request.result || null);
    };
    request.onerror = () => {
      console.error("Cache retrieval error for URL:", url, request.error);
      reject(request.error);
    };
  });
}

async function saveToCache(key, data) {
  const db = await openDB();

  const tx = db.transaction("cache", "readwrite");
  const store = tx.objectStore("cache");
  const timestamp = Date.now();

  await store.put({ key, data, timestamp });

  await tx.done;

  await enforceSizeLimit(db, 10 * 1024 * 1024); // 10MB
}

async function enforceSizeLimit(db, maxBytes) {
  const tx = db.transaction("cache", "readwrite");
  const store = tx.objectStore("cache");

  const allItems = await new Promise((resolve, reject) => {
    const request = store.getAll();
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });

  let totalSize = 0;
  const items = allItems.map((item) => {
    const size = item.key.length + item.data.length;
    totalSize += size;
    return { ...item, size };
  });

  if (totalSize > maxBytes) {
    items.sort((a, b) => a.timestamp - b.timestamp);
    for (const item of items) {
      if (totalSize <= maxBytes) break;
      await new Promise((resolve, reject) => {
        const del = store.delete(item.key);
        del.onsuccess = () => resolve();
        del.onerror = () => reject(del.error);
      });
      totalSize -= item.size;
    }
  }

  await new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

async function estimateIndexedDBSize(dbName, storeName) {
  const db = await new Promise((resolve, reject) => {
    const req = indexedDB.open(dbName);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });

  const tx = db.transaction(storeName, "readonly");
  const store = tx.objectStore(storeName);
  const getAllReq = store.getAll();

  return new Promise((resolve, reject) => {
    getAllReq.onsuccess = () => {
      const items = getAllReq.result;
      let totalSize = 0;

      for (const item of items) {
        const json = JSON.stringify(item);
        totalSize += new Blob([json]).size;
      }

      resolve(totalSize); // bytes
    };
    getAllReq.onerror = () => reject(getAllReq.error);
  });
}

// --- レース保存まわりの共通処理（kaiseki.js / result.js 共用） ---

// statusEl は jQuery オブジェクトでも DOM 要素でも受け付ける
function setSaveStatus(statusEl, text) {
  if (!statusEl) return;
  if (typeof statusEl.text === "function") {
    statusEl.text(text);
  } else {
    statusEl.textContent = text;
  }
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

function getRaceClassValue(text, gradeTypeClass = "") {
  const gradeTypeMatch = gradeTypeClass.match(/\bIcon_GradeType([123])\b/);
  if (gradeTypeMatch) {
    return String({ 1: 9, 2: 8, 3: 7 }[gradeTypeMatch[1]]);
  }
  const matchedRaceRank = raceRank.find(([name]) => text.includes(name));
  return matchedRaceRank ? String(matchedRaceRank[1]) : null;
}

/**
 * 出走馬の馬ページを非表示iframeで順に開き、/save_horse_for_race 経由で
 * horse_data_dtl を更新する。最大2頭並列、馬ごとに約1秒のインターバル。
 *
 * @param {string[]} horseIds 対象馬ID
 * @param {string} cutoffDate iframeに渡す race_date（この日より前の過去走のみ保存）
 * @param {jQuery|Element} statusEl 進捗表示先
 * @param {string} [skipBeforeDate] この日付以降が保存済みならスキップ（省略時はcutoffDate）
 */
async function saveAllHorsesForRace(horseIds, cutoffDate, statusEl, skipBeforeDate) {
  const results = { saved: 0, skipped: 0, failed: [], skippedDetails: [] };
  const CONCURRENCY = 2;
  const total = horseIds.length;
  const skipBefore = skipBeforeDate || cutoffDate;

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

  async function processOne(iframe, horseId) {
    // DB事前チェック: skipBefore 以前の過去走が保存済みならnetkeibaにアクセスせずスキップ
    try {
      const statusRes = await fetch(
        `http://localhost:5000/horse_save_status/${horseId}?before=${encodeURIComponent(skipBefore)}`,
      );
      if (statusRes.ok) {
        const status = await statusRes.json();
        if (status.skip) {
          results.skipped++;
          results.skippedDetails.push(
            `${horseId} (saved_through:${status.saved_through_date} >= before:${skipBefore})`,
          );
          console.log(
            `[horse save] ${horseId} 既存スキップ: 登録済み日付=${status.saved_through_date}, 今回日付=${skipBefore}`,
          );
          setSaveStatus(
            statusEl,
            `[${doneCount}/${total}頭] 既存データのためスキップ (${horseId})`,
          );
          return false;
        }
      }
    } catch (e) {
      console.warn(
        `[horse save] ${horseId} ステータス取得失敗、通常保存にフォールバック:`,
        e,
      );
    }

    setSaveStatus(statusEl, `[${doneCount}/${total}頭] 馬データ描画・保存中... (${horseId})`);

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

      console.log(`[horse save iframe] ${horseId}:`, result);

      if (!result.success) {
        results.failed.push({ horseId, reason: result.error });
      } else if (result.result?.skipped) {
        results.skipped++;
        results.skippedDetails.push(`${horseId} (DB:${result.result.db_race_count} >= HTML:${result.result.html_race_count})`);
      } else {
        results.saved++;
      }
    } catch (error) {
      console.error(`[horse save] ${horseId} 失敗:`, error);
      results.failed.push({ horseId, reason: error.message });
    }
    return true;
  }

  async function worker(iframe) {
    while (nextIndex < horseIds.length) {
      const horseId = horseIds[nextIndex++];
      const didFetch = await processOne(iframe, horseId);
      doneCount++;
      if (didFetch && nextIndex < horseIds.length) {
        setSaveStatus(statusEl, `[${doneCount}/${total}頭] 待機中...`);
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

  let summary = `馬データ: 更新${results.saved}頭 / スキップ${results.skipped}頭`;
  if (results.skippedDetails.length > 0) {
    console.log("[horse save] スキップ内訳:", results.skippedDetails);
  }
  if (results.failed.length > 0) {
    summary += ` / 失敗${results.failed.length}頭`;
    console.warn("[horse save] 失敗した馬:", results.failed);
  }
  setSaveStatus(statusEl, summary);

  return results;
}
