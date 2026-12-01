// 공연장 주변 편의시설 (#9) — 실내 쉼터·화장실·음수대·자판기, 종류별 가장 가까운 곳을 크게
// 실내 쉼터는 엔진이 facilities 에 type "실내 쉼터" 로 넣어 주면 나타난다
import { esc, venueName, levelOf, LEVELS } from "../util.js";
import { t } from "../i18n.js";
import { icon } from "./icons.js";

const TYPES = [
  { key: "실내 쉼터", icon: icon.shelter(24), optional: true },
  { key: "화장실", icon: icon.restroom(24) },
  { key: "음수대", icon: icon.water(24) },
  { key: "자판기", icon: icon.cup(24) },
  { key: "간이편의점", icon: icon.store(24), optional: true },
];

export function fmtDist(m) {
  if (m == null) return "-";
  return m >= 1000 ? `${(m / 1000).toFixed(1)}km` : `${Math.round(m)}m`;
}

export function mapUrl(f) {
  if (f.lat == null || f.lng == null) return null;
  return `https://map.kakao.com/link/map/${encodeURIComponent(`${f.type} ${f.place}`)},${f.lat},${f.lng}`;
}

export function nearest(show, type) {
  return (show.facilities ?? [])
    .filter((f) => f.type === type)
    .sort((a, b) => (a.distance_m ?? 1e9) - (b.distance_m ?? 1e9));
}

// 여름 주의 단계 이상이면 음수대·자판기를 맨 앞으로 (#9)
function orderedTypes(show) {
  const lv = levelOf(show);
  const rank = LEVELS[lv]?.rank ?? -1;
  if (show.season !== "summer" || rank < (LEVELS.caution?.rank ?? 1)) return TYPES;
  const first = ["음수대", "자판기"];
  return [...TYPES.filter((x) => first.includes(x.key)).sort((a, b) => first.indexOf(a.key) - first.indexOf(b.key)), ...TYPES.filter((x) => !first.includes(x.key))];
}

export function facilitiesCard(show) {
  const groups = orderedTypes(show).map((tp) => ({ ...tp, items: nearest(show, tp.key) })).filter((g) => !g.optional || g.items.length);

  // 종류마다 가까운 순으로 3곳: 첫 곳은 크게, 나머지 두 곳은 아래 줄로 (모두 지도 링크)
  const item = (f, first) => {
    const url = mapUrl(f);
    const inner = `<b class="fac-dist">${fmtDist(f.distance_m)}</b><span class="fac-place">${esc(f.place)}${f.detail ? ` <small>${esc(f.detail)}</small>` : ""}</span>`;
    const cls = `fac-item${first ? " is-first" : ""}`;
    return `<li>${url ? `<a class="${cls}" href="${url}" target="_blank" rel="noopener">${inner}</a>` : `<span class="${cls}">${inner}</span>`}</li>`;
  };
  const tile = (g) => {
    const name = t(`fac.${g.key}`);
    const head = `<div class="fac-head"><span class="fac-icon" aria-hidden="true">${g.icon}</span><span class="fac-name">${name}</span></div>`;
    if (!g.items.length) return `<div class="fac-tile is-empty">${head}<span class="fine">${t("fac.none")}</span></div>`;
    return `<div class="fac-tile">${head}<ol class="fac-list">${g.items.slice(0, 3).map((f, i) => item(f, i === 0)).join("")}</ol></div>`;
  };

  return `
  <section class="block">
    <h2>${t("fac.title")}</h2>
    <div class="fac-grid fac-${groups.length}">${groups.map(tile).join("")}</div>
    <p class="fine">${t("fac.note", { v: esc(venueName(show.venue)) })}</p>
  </section>`;
}
