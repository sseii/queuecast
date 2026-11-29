// 줄 서는 시간 한눈에: 줄 시작부터 공연 시작까지를 한 줄 띠로.
// 시간마다 단계 색과 체감온도, 위에는 '이때 도착'·'가장 더운(추운) 시간'.
// 추천 도착 전 시간은 흐리게 — 미리 와서 줄 설 필요가 없는 시간.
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
  const pos = (hhmm) => pct(min(hhmm));

  // 시간별 칸: 정시부터 다음 정시(또는 공연 시작)까지
  const cells = rows
    .filter((r) => min(r.time) < e)
    .map((r, i, arr) => {
      const from = Math.max(s, min(r.time));
      const to = Math.min(e, arr[i + 1] ? min(arr[i + 1].time) : min(r.time) + 60);
      return { r, from, to };
    })
    .filter((c) => c.to > c.from);

  const arrive = show.recommended_arrival && min(show.recommended_arrival) > s && min(show.recommended_arrival) < e ? show.recommended_arrival : null;
  const peak = show.risk?.peak_time && level !== "safe" ? show.risk.peak_time : null;
  const parking = show.parking_full_eta;
  const parkingBefore = parking && min(parking) <= s;
  const parkingInside = parking && !parkingBefore && min(parking) < e;

  // 양 끝 가까이 있는 표시는 띠 밖으로 넘치지 않게 안쪽으로 붙인다
  const pin = (time, ic, label, cls) => {
    const x = pos(time);
    const edge = x > 78 ? "is-right" : x < 22 ? "is-left" : "";
    return `
    <span class="rb-pin ${cls} ${edge}" style="--x:${x}%">
      <span class="rb-pin-chip"><i>${icon[ic](14)}</i><b>${esc(time)}</b><span class="rb-pin-label">${label}</span></span>
    </span>`;
  };

  return `
  <section class="block ribbon-block">
    <div class="block-head">
      <h2>${t("rb.title")}</h2>
      ${parkingBefore ? `<span class="rb-note">${icon.parking(14)}${t("rb.parking.before", { t: esc(parking) })}</span>` : ""}
    </div>
    <div class="ribbon">
      <div class="rb-pins">
        ${arrive ? pin(arrive, "walk", t("rb.arrive"), "is-pick") : ""}
        ${peak ? pin(peak, "thermo", t(show.season === "summer" ? "rb.hot" : "rb.cold"), `is-peak lv-${esc(level)}`) : ""}
      </div>
      <div class="rb-track" role="img" aria-label="${t("rb.aria", { a: esc(a), b: esc(b), arr: esc(arrive ?? "-") })}">
        ${cells
          .map((c) => {
            const early = arrive && c.to <= min(arrive);
            const half = arrive && !early && c.from < min(arrive);
            return `<span class="rb-cell lv-dot-${esc(c.r.level)} ${early ? "is-early" : ""}" style="flex:${c.to - c.from}"
              title="${esc(c.r.time)} ${round1(c.r.feel)}° ${levelName(c.r.level)}">
              ${half ? `<span class="rb-fade" style="width:${((min(arrive) - c.from) / (c.to - c.from)) * 100}%"></span>` : ""}
              <em>${round1(c.r.feel)}°</em></span>`;
          })
          .join("")}
      </div>
      <div class="rb-axis">
        <span class="rb-end is-start"><i>${icon.queue(14)}</i><b>${esc(a)}</b><small>${t("rb.queue")}</small></span>
        ${parkingInside ? `<span class="rb-mid" style="--x:${pos(parking)}%"><i>${icon.parking(14)}</i><b>${esc(parking)}</b><small>${t("rb.parking")}</small></span>` : ""}
        <span class="rb-end is-show"><i>${icon.spark(14)}</i><b>${esc(b)}</b><small>${t("rb.show")}</small></span>
      </div>
      ${arrive ? `<p class="rb-hint">${t("rb.hint", { t: esc(arrive) })}</p>` : ""}
    </div>
  </section>`;
}
