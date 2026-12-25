/* Roundbench v4.12 · 操作、总览、结论页的界面文字（中文 / English / 한국어）
   写法和 语言/面板.js 一样。状态、阶段的名称（进行中、已中断、质询 1……）不写在这里，用 状态.js 的那一套。 */
(function () {
  'use strict';
  const R = [
    [`flow.stop`, `停止`, `Stop`, `중지`],
    [`flow.stopSure`, `确定停止？`, `Stop now?`, `중지할까요?`],
    [`flow.stopping`, `正在停止`, `Stopping`, `중지하는 중`],
    [`flow.wrap`, `到此收尾`, `Wrap up`, `여기서 마무리`],
    [`flow.wrapping`, `正在收尾`, `Wrapping up`, `마무리하는 중`],
    [`flow.resume`, `接着跑`, `Continue`, `이어서 진행`],
    [`flow.resumeAt`, `从{p}接着跑`, `Continue from {p}`, `{p}부터 이어서`],
    [`flow.resuming`, `正在接上`, `Resuming`, `이어 가는 중`],
    [`flow.saved`, `已保存 {n} 份发言`, `{n} statements saved`, `발언 {n}개 저장됨`],
    [`flow.saved.one`, `已保存 {n} 份发言`, `1 statement saved`, `발언 {n}개 저장됨`],
    [`flow.stoppedAt`, `停在{p}`, `Stopped at {p}`, `{p}에서 멈춤`],
    [`flow.left`, `{name} 会在自己的窗口里写完`, `{name} will finish in its own window`, `{name} · 자체 창에서 마저 작성`],
    [`flow.leftIt`, `还会在自己的窗口里写完`, `it will finish in its own window`, `자체 창에서 마저 작성`],
    [`flow.other`, `换一位回答`, `Ask someone else`, `다른 멤버에게`],
    [`flow.otherTo`, `换 {name} 回答`, `Ask {name} instead`, `{name}에게 묻기`],
    [`flow.recheck`, `再查一次`, `Check again`, `다시 확인`],
    [`flow.need`, `需要你`, `Needs you`, `확인할 일`],
    [`flow.earlier`, `更早`, `Earlier`, `이전`],
    [`flow.feed`, `动态`, `Activity`, `활동`],
    [`flow.agree`, `一致`, `Agreed`, `의견 일치`],
    [`flow.dissent`, `{n} 处分歧`, `{n} open issues`, `이견 {n}건`],
    [`flow.dissent.one`, `{n} 处分歧`, `1 open issue`, `이견 {n}건`],
    [`flow.dissent.some`, `仍有分歧`, `Still split`, `이견 남음`],
    [`flow.judge`, `什么能分出对错`, `What would settle it`, `판가름할 근거`],
    [`flow.pace`, `照这样，{t} 用完`, `Gone by {t}`, `이대로면 {t} 소진`],
    [`flow.loginCopied`, `登录命令已复制，粘贴到终端运行`, `Sign-in command copied. Paste it into a terminal`, `로그인 명령을 복사했어요. 터미널에 붙여 넣으세요`],
    [`flow.skip`, `跳到正文`, `Skip to content`, `본문으로 건너뛰기`],
    [`flow.tabQ`, `题目`, `Question`, `질문`],
    [`flow.try`, `和 {name} 会商一下：`, `Consult {name} about `, `{name}와 회의해 줘: `],
    [`flow.tryCopied`, `已复制，去 Claude 的窗口里粘贴`, `Copied. Paste it into a Claude window`, `복사했어요. Claude 창에 붙여 넣으세요`],
    [`flow.demo`, `看演示`, `Watch the demo`, `데모 보기`],
    [`flow.setOld`, `没读到最新设置`, `Couldn’t load the latest settings`, `최신 설정을 읽지 못했어요`],
    [`flow.tokens`, `{n} token`, `{n} tokens`, `{n} 토큰`],
    [`flow.wan`, ` 万`, `k`, `만`],
    [`flow.calls`, `{n} 次调用`, `{n} calls`, `호출 {n}회`],
    [`flow.calls.one`, `{n} 次调用`, `1 call`, `호출 {n}회`],
    [`flow.costIn`, `输入 {n}`, `Input {n}`, `입력 {n}`],
    [`flow.costCached`, `（缓存 {n}）`, ` ({n} cached)`, `(캐시 {n})`],
    [`flow.costOut`, `输出 {n}`, `Output {n}`, `출력 {n}`],
    [`flow.stillUnknown`, `刚查过，还是没能核实`, `Checked just now. Still unconfirmed`, `방금 확인했지만 아직 알 수 없어요`],
    [`flow.uncheck`, `没查成，读不到数据`, `Couldn't check. No connection`, `확인하지 못했어요. 연결이 안 돼요`],
  ];
  const d = { zh: {}, en: {}, ko: {} };
  for (const [k, zh, en, ko] of R) { d.zh[k] = zh; d.en[k] = en; d.ko[k] = ko; }
  if (window.I18N) window.I18N.add(d); else (window.I18N_PENDING = window.I18N_PENDING || []).push(d);
})();
