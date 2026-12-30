/* Roundbench v4.12 · 「开一场」的界面文字（中文 / English / 한국어）
   写法和 语言/面板.js 一样：一行一个词条 [键, 中文, English, 한국어]。状态、阶段的名称不写在这里，用 状态.js 的那一套。 */
(function () {
  'use strict';
  const R = [
    [`start.ph`, `想讨论什么？`, `What’s on your mind?`, `무엇을 논의할까요?`],
    [`start.follow`, `接着问…`, `Ask a follow-up…`, `이어서 묻기…`],
    [`start.aria`, `开一场会商`, `Start a session`, `회의 시작`],
    [`start.kind`, `方式`, `Format`, `방식`],
    [`start.ask`, `单问`, `Ask one`, `질문`],
    [`start.debate`, `辩论`, `Debate`, `토론`],
    [`start.who`, `谁来回答`, `Who answers`, `답할 멤버`],
    [`start.seats`, `席位`, `Seats`, `자리`],
    [`start.vs`, `对`, `vs`, `대`],
    [`start.mod`, `主持`, `Moderator`, `사회자`],
    [`start.noMod`, `不主持`, `No moderator`, `사회자 없음`],
    [`start.any`, `不限`, `Any side`, `자유`],
    [`start.pro`, `正方`, `For`, `찬성`],
    [`start.con`, `反方`, `Against`, `반대`],
    [`start.neutral`, `中立`, `Neutral`, `중립`],
    [`start.seatAria`, `{seat} · {name} · 换人`, `{seat} · {name} · change`, `{seat} · {name} · 바꾸기`],
    [`start.stAria`, `{name}的立场：{st}`, `{name}’s side: {st}`, `{name}의 입장: {st}`],
    [`start.add`, `加一位`, `Add a third`, `한 명 더`],
    [`start.drop`, `去掉`, `Remove`, `빼기`],
    [`start.rounds`, `质询轮数`, `Cross-examination rounds`, `질의 횟수`],
    [`start.rounds0`, `不质询`, `No cross-exam`, `질의 없음`],
    [`start.go`, `开始`, `Start`, `시작`],
    [`start.going`, `正在开始`, `Starting`, `시작하는 중`],
    [`start.back`, `{t}后恢复`, `Back in {t}`, `{t} 후 회복`],
    [`start.out`, `额度用完`, `Out of quota`, `한도 소진`],
    [`start.login`, `需要登录`, `Sign in needed`, `로그인 필요`],
    [`start.missing`, `没安装`, `Not installed`, `설치 안 됨`],
  ];
  const d = { zh: {}, en: {}, ko: {} };
  for (const [k, zh, en, ko] of R) { d.zh[k] = zh; d.en[k] = en; d.ko[k] = ko; }
  if (window.I18N) window.I18N.add(d); else (window.I18N_PENDING = window.I18N_PENDING || []).push(d);
})();
