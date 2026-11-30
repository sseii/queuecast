// 줄 서는 시간 한눈에: 줄 시작부터 공연 시작까지를 한 줄 띠로.
// - 맨 위에 '언제 줄 서면 좋은지'를 크게
// - 띠 위 보라 괄호 = 줄 서기 추천 구간(추천 도착 ~ 공연 시작), 그 전은 흐리게
// - 시간마다 단계 색과 체감온도, 가장 덥거나 추운 칸엔 온도계 표시
// - 예보가 없는 시간은 회색 빈칸 (칸이 밀려 보이지 않게)
import { esc, round1, levelName, levelOf } from "../util.js";
import { t } from "../i18n.js";
import { icon } from "./icons.js";

const min = (hhmm) => {
  const [h, m] = String(hhmm).split(":").map(Number);
  return h * 60 + (m || 0);
};

export function queueRibbon(show) {
  const rows = show.hourly ?? [];
  const a = show.wait_window?.start, b = show.start_time;
  const level = levelOf(show);
  if (!rows.length || !a || !b || level === "pending") return "";
  const s = min(a), e = min(b);
  if (e <= s) return "";
  const pct = (m) => Math.max(0, Math.min(100, ((m - s) / (e - s)) * 100));

  // 시간별 값은 그 정시부터 한 시간을 대표한다. 비는 구간은 회색 칸으로 채운다.
  const segs = [];
  let cur = s;
  rows
    .slice()
    .sort((x, y) => min(x.time) - min(y.time))
    .forEach((r) => {
      const from = Math.max(s, min(r.time));
      const to = Math.min(e, min(r.time) + 60);
      if (to <= from) return;
      if (from > cur) segs.push({ from: cur, to: from, gap: true });
      segs.push({ from, to, r });
      cur = Math.max(cur, to);
    });
  if (cur < e) segs.push({ from: cur, to: e, gap: true });

  const arriveRaw = show.recommended_arrival;
  const arrive = arriveRaw && min(arriveRaw) >= s && min(arriveRaw) < e ? arriveRaw : a;
  const arriveM = min(arrive);
  const peakTime = show.risk?.peak_time && level !== "safe" ? show.risk.peak_time : null;
  const parking = show.parking_full_eta;
  const parkingBefore = parking && min(parking) <= s;
  const parkingInside = parking && !parkingBefore && min(parking) < e;

  // 추천 구간 괄호: 왼쪽 끝 위치에 따라 이름표를 안쪽으로 붙인다
  const zl = pct(arriveM);
  const edge = zl > 45 ? "is-right" : "";
  const headKey = level === "safe" ? "rb.head.safe" : "rb.head";
  const subKey = level === "safe" ? "rb.sub.safe" : "rb.sub";

  return `
  <section class="block ribbon-block">
    <div class="block-head">
      <h2>${t("rb.title")}</h2>
      ${parkingBefore ? `<span class="rb-note">${icon.parking(14)}${t("rb.parking.before", { t: esc(parking) })}</span>` : ""}
    </div>
    <p class="rb-head"><i>${icon.walk(18)}</i><span><b>${t(headKey, { t: esc(arrive) })}</b><small>${t(subKey, { t: esc(arrive) })}</small></span></p>
    <div class="ribbon">
      <div class="rb-zone ${edge}" style="--l:${zl}%">
        <span class="rb-zone-chip">${t("rb.zone")} <b>${esc(arrive)}~${esc(b)}</b></span>
      </div>
      <div class="rb-track" role="img" aria-label="${t("rb.aria", { a: esc(a), b: esc(b), arr: esc(arrive) })}">
        ${segs
          .map((g) => {
            const early = g.to <= arriveM;
            const half = !early && g.from < arriveM;
            const fade = half ? `<span class="rb-fade" style="width:${((arriveM - g.from) / (g.to - g.from)) * 100}%"></span>` : "";
            if (g.gap) return `<span class="rb-cell is-gap ${early ? "is-early" : ""}" style="flex:${g.to - g.from}" title="${t("rb.gap")}">${fade}<em>${t("rb.gap")}</em></span>`;
            const peak = peakTime && g.r.time === peakTime;
            return `<span class="rb-cell lv-dot-${esc(g.r.level)} ${early ? "is-early" : ""} ${peak ? "is-peak" : ""}" style="flex:${g.to - g.from}"
              title="${esc(g.r.time)} ${round1(g.r.feel)}° ${levelName(g.r.level)}">${fade}
              <em>${peak ? icon.thermo(14) : ""}${round1(g.r.feel)}°</em></span>`;
          })
          .join("")}
      </div>
      <div class="rb-axis">
        <span class="rb-end is-start"><i>${icon.queue(14)}</i><b>${esc(a)}</b><small>${t("rb.queue")}</small></span>
        ${parkingInside ? `<span class="rb-mid" style="--x:${pct(min(parking))}%"><i>${icon.parking(14)}</i><b>${esc(parking)}</b><small>${t("rb.parking")}</small></span>` : ""}
        <span class="rb-end is-show"><i>${icon.spark(14)}</i><b>${esc(b)}</b><small>${t("rb.show")}</small></span>
      </div>
      ${peakTime ? `<p class="rb-hint">${icon.thermo(14)} ${t(show.season === "summer" ? "rb.peak.hot" : "rb.peak.cold", { t: esc(peakTime), f: round1(show.risk.peak_feel) })}</p>` : ""}
    </div>
  </section>`;
}
