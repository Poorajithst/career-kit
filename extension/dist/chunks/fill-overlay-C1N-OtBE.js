import{o as e}from"./chunk-vqPEJQhX.js";import{B as t,H as n,i as r,r as i,t as a,z as o}from"./theme-kBtb9t-p.js";import{t as s}from"./debug-log-DhyH2XsD.js";var c=e(t(),1),l=e(n(),1);function u(){return`
    :host {
      all: initial !important;
      position: fixed !important;
      bottom: 20px !important;
      right: 20px !important;
      z-index: 2147483647 !important;
      pointer-events: none !important;
    }

    * { box-sizing: border-box; margin: 0; padding: 0; }

    /* ── Theme ── */
    .mira-widget {
      --bg: #F4F2F0;
      --bg-alt: #FCFBFB;
      --fg: #1A1A1A;
      --muted: #999;
      --dim: rgba(26,26,26,0.25);
      --border: #DCD8D3;
      --green: #10B981;
      --amber: #F59E0B;
      --red: #EF4444;

      pointer-events: auto;
      font-family: 'Inter', system-ui, -apple-system, sans-serif;
      font-size: 13px;
      line-height: 1.4;
      color: var(--fg);
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 12px;
      box-shadow: 0 12px 40px rgba(0,0,0,0.12), 0 4px 12px rgba(0,0,0,0.05);
      width: 340px;
      overflow: hidden;
      position: relative;
      transform-origin: bottom right;
    }

    .mira-widget.dark {
      --bg: #2A2825;
      --bg-alt: #252320;
      --fg: #E8E6E3;
      --muted: #807D78;
      --dim: rgba(232,230,227,0.20);
      --border: rgba(232,230,227,0.12);
      box-shadow: 0 12px 40px rgba(0,0,0,0.3), 0 4px 12px rgba(0,0,0,0.15);
    }

    /* ── Header ── */
    .ov-header {
      display: flex; align-items: center; justify-content: space-between;
      padding: 10px 14px;
      border-bottom: 1px solid var(--border);
    }
    .ov-header-left { display: flex; align-items: center; gap: 6px; }
    .ov-header-title { font-size: 13px; font-weight: 500; letter-spacing: -0.01em; }
    .ov-header-right { display: flex; align-items: center; gap: 6px; }
    .ov-btn-icon {
      display: flex; align-items: center; gap: 4px;
      background: none; border: none; padding: 3px 4px; border-radius: 4px;
      font-family: inherit; font-size: 10px; font-weight: 500;
      color: var(--muted); cursor: pointer; transition: color 0.15s, background 0.15s;
      text-transform: uppercase; letter-spacing: 0.04em;
    }
    .ov-btn-icon:hover { color: var(--fg); background: var(--dim); }
    .ov-divider { width: 1px; height: 14px; background: var(--border); }

    /* ── Shared ── */
    .ov-pad { padding: 14px; }
    .ov-center { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; padding: 24px 14px; }
    .ov-row { display: flex; align-items: center; }
    .ov-row-between { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
    .ov-label { font-size: 10px; font-weight: 500; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); font-family: inherit; }
    .ov-dot { width: 6px; height: 6px; border-radius: 50%; flex-shrink: 0; }
    .ov-dot-active { background: var(--fg); }
    .ov-dot-green { background: var(--green); }
    .ov-dot-amber { background: var(--amber); }
    .ov-dot-red { background: var(--red); }
    .ov-dim { color: var(--muted); }

    /* ── ML Loading ── */
    .ov-loading-text { font-size: 13px; font-weight: 500; font-family: inherit; }

    /* ── Filling ── */
    .ov-shimmer-group { display: flex; flex-direction: column; gap: 8px; margin-top: 12px; }
    .ov-shimmer {
      height: 8px; border-radius: 4px;
      background: linear-gradient(90deg, var(--border) 25%, var(--bg) 50%, var(--border) 75%);
      background-size: 200% 100%; animation: shimmer 1.5s infinite linear;
    }
    @keyframes shimmer { to { background-position: -200% 0; } }

    /* ── Result ── */
    .ov-result-title { font-size: 15px; font-weight: 500; letter-spacing: -0.01em; margin-top: 2px; font-family: inherit; }
    .ov-result-count { font-size: 13px; font-weight: 500; white-space: nowrap; flex-shrink: 0; font-family: inherit; }
    .ov-bar-track { display: flex; height: 4px; border-radius: 4px; overflow: hidden; background: var(--dim); }
    .ov-bar-seg { height: 100%; }
    .ov-green { background: var(--green); }
    .ov-amber { background: var(--amber); }
    .ov-red { background: var(--red); }

    /* ── Log toggle ── */
    .ov-log-btn {
      display: flex; align-items: center; justify-content: center; gap: 4px;
      width: 100%; padding: 7px 12px;
      background: var(--bg-alt); border: 1px solid var(--border); border-radius: 6px;
      font-family: inherit; font-size: 10px; font-weight: 500;
      text-transform: uppercase; letter-spacing: 0.06em;
      color: var(--fg); cursor: pointer; transition: border-color 0.15s;
    }
    .ov-log-btn:hover { border-color: var(--muted); }

    /* ── Log panel ── */
    .ov-log-panel { border-top: 1px solid var(--border); background: var(--bg-alt); overflow: hidden; }
    .ov-log-panel-head {
      display: flex; justify-content: flex-end;
      padding: 6px 10px 0;
    }
    .ov-copy-btn {
      all: unset; cursor: pointer;
      display: inline-flex; align-items: center; gap: 4px;
      padding: 3px 8px; border-radius: 6px;
      font-size: 10px; color: var(--muted);
      transition: color 120ms, background 120ms;
    }
    .ov-copy-btn:hover { color: var(--fg); background: rgba(0,0,0,0.04); }
    .mira-widget.dark .ov-copy-btn:hover { background: rgba(255,255,255,0.05); }
    .ov-log-scroll { max-height: 280px; overflow-y: auto; padding: 6px 14px 14px; }
    .ov-log-scroll::-webkit-scrollbar { width: 4px; }
    .ov-log-scroll::-webkit-scrollbar-track { background: transparent; }
    .ov-log-scroll::-webkit-scrollbar-thumb { background: var(--border); border-radius: 4px; }

    /* ── Log group — matches fill-bar.tsx ── */
    .ov-log-group { margin-bottom: 10px; }
    .ov-log-group:last-child { margin-bottom: 0; }
    .ov-log-group-head {
      display: flex; align-items: center; gap: 6px;
      padding: 6px 0 4px; position: sticky; top: 0;
      background: var(--bg-alt); z-index: 1;
    }
    .ov-log-group-name { font-size: 10px; font-weight: 500; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; font-family: inherit; }
    .ov-log-group-count { font-size: 10px; color: var(--dim); font-family: inherit; }

    /* ── Log item — matches fill-bar.tsx LogItem ── */
    .ov-log-item {
      padding: 4px 6px; border-radius: 4px;
      transition: background 0.1s;
    }
    .ov-log-item:hover { background: var(--dim); }
    .ov-log-item-top { display: flex; align-items: center; gap: 4px; }
    .ov-log-item-field {
      font-size: 11px; color: var(--fg); opacity: 0.6;
      flex: 1; min-width: 0;
      overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
      font-family: inherit;
    }
    .ov-log-item-detail {
      font-size: 10px; color: var(--muted); margin-top: 1px;
      overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
      font-family: inherit;
    }
    .ov-log-item-detail.muted { opacity: 0.7; }

    /* Tags — ML, AB badges matching fill-bar */
    .ov-tag {
      flex-shrink: 0; font-size: 8px; font-weight: 500; font-family: inherit;
      padding: 1px 4px; border-radius: 3px;
      background: var(--dim); color: var(--muted);
    }
    .ov-tag-green { background: rgba(16,185,129,0.1); color: #059669; }
    .ov-tag-amber { background: rgba(245,158,11,0.1); color: #d97706; }

    /* ── Log overflow button ── */
    .ov-log-more {
      display: block; width: 100%; text-align: center;
      padding: 6px 0; margin-top: 4px;
      font-size: 10px; font-family: inherit;
      color: var(--muted); background: none; border: none;
      cursor: pointer; transition: color 0.15s;
    }
    .ov-log-more:hover { color: var(--fg); }

    /* ── Timer ── */
    .ov-timer-track { position: absolute; bottom: 0; left: 0; width: 100%; height: 2px; }
    .ov-timer-bar {
      height: 100%; width: 100%; background: var(--fg); opacity: 0.12;
      animation: shrink 8s linear forwards; transform-origin: left;
    }
    .ov-timer-bar.paused { animation-play-state: paused; }
    @keyframes shrink { from { width: 100%; } to { width: 0%; } }

    @media (prefers-reduced-motion: reduce) {
      .ov-shimmer, .ov-timer-bar { animation: none; }
    }
  `}var d=o(),f={type:`spring`,stiffness:400,damping:30,mass:.8},p=[.25,.1,.25,1],m={initial:{opacity:0,y:6},animate:{opacity:1,y:0},exit:{opacity:0,y:-4},transition:{duration:.2,ease:p}},h=10;function g({state:e,onDismiss:t,onPauseDismiss:n,onResumeDismiss:a,onOpenPanel:o,onToggleTheme:s}){let[c,u]=(0,l.useState)(!1);return(0,d.jsx)(r,{children:e.visible&&(0,d.jsxs)(i.div,{className:`mira-widget ${e.isDark?`dark`:``}`,initial:{opacity:0,x:`110%`},animate:{opacity:1,x:0},exit:{opacity:0,x:`110%`},transition:f,onMouseEnter:e.timerActive&&!c?n:void 0,onMouseLeave:e.timerActive&&!c?a:void 0,children:[(0,d.jsxs)(`div`,{className:`ov-header`,children:[(0,d.jsxs)(`div`,{className:`ov-header-left`,children:[(0,d.jsx)(k,{}),(0,d.jsx)(`span`,{className:`ov-header-title`,children:`Mira`})]}),(0,d.jsxs)(`div`,{className:`ov-header-right`,children:[(0,d.jsx)(`button`,{className:`ov-btn-icon`,onClick:s,title:e.isDark?`Switch to light`:`Switch to dark`,children:(0,d.jsx)(r,{mode:`wait`,children:(0,d.jsx)(i.div,{initial:{opacity:0,rotate:-30,scale:.8},animate:{opacity:1,rotate:0,scale:1},exit:{opacity:0,rotate:30,scale:.8},transition:{duration:.2},style:{display:`flex`},children:e.isDark?(0,d.jsx)(O,{}):(0,d.jsx)(D,{})},e.isDark?`moon`:`sun`)})}),(0,d.jsx)(`button`,{className:`ov-btn-icon`,onClick:o,title:`Open Side Panel`,children:(0,d.jsx)(j,{})}),(0,d.jsx)(`div`,{className:`ov-divider`}),(0,d.jsx)(`button`,{className:`ov-btn-icon`,onClick:t,title:`Dismiss`,children:(0,d.jsx)(M,{})})]})]}),(0,d.jsxs)(r,{mode:`wait`,children:[e.phase===`ml-loading`&&(0,d.jsx)(_,{},`ml`),e.phase===`filling`&&(0,d.jsx)(v,{},`fill`),e.result&&(0,d.jsx)(y,{result:e.result,logs:e.logs,pageUrl:e.pageUrl,logExpanded:c,onToggleLog:()=>{u(e=>!e),n()},onOpenPanel:o},`result`)]}),e.timerActive&&(0,d.jsx)(`div`,{className:`ov-timer-track`,children:(0,d.jsx)(`div`,{className:`ov-timer-bar ${e.timerPaused?`paused`:``}`})})]},`overlay`)})}function _(){return(0,d.jsxs)(i.div,{className:`ov-center`,...m,children:[(0,d.jsx)(i.div,{animate:{rotate:360},transition:{duration:1,repeat:1/0,ease:`linear`},style:{display:`flex`,color:`var(--fg)`},children:(0,d.jsx)(A,{})}),(0,d.jsx)(i.span,{className:`ov-loading-text`,animate:{opacity:[1,.4,1]},transition:{duration:2,repeat:1/0,ease:`easeInOut`},children:`Initializing ML model…`})]})}function v(){return(0,d.jsxs)(i.div,{className:`ov-pad`,...m,children:[(0,d.jsxs)(`div`,{className:`ov-row-between`,children:[(0,d.jsxs)(`div`,{className:`ov-row`,style:{gap:6},children:[(0,d.jsx)(i.div,{className:`ov-dot ov-dot-active`,animate:{scale:[1,1.5,1],opacity:[1,.3,1]},transition:{duration:1.5,repeat:1/0,ease:`easeInOut`}}),(0,d.jsx)(`span`,{className:`ov-label`,children:`Filling application…`})]}),(0,d.jsx)(i.div,{animate:{rotate:360},transition:{duration:.8,repeat:1/0,ease:`linear`},style:{display:`flex`,color:`var(--muted)`},children:(0,d.jsx)(A,{})})]}),(0,d.jsx)(`div`,{className:`ov-shimmer-group`,children:[100,72,85].map((e,t)=>(0,d.jsx)(i.div,{className:`ov-shimmer`,style:{width:`${e}%`},initial:{opacity:0,scaleX:.3},animate:{opacity:1,scaleX:1},transition:{duration:.3,delay:t*.1,ease:p}},t))})]})}function y({result:e,logs:t,pageUrl:n,logExpanded:a,onToggleLog:o,onOpenPanel:c}){let[u,f]=(0,l.useState)(!1),h=(0,l.useCallback)(()=>{let r=s(e,t,n);navigator.clipboard.writeText(r).then(()=>{f(!0),setTimeout(()=>f(!1),2e3)},()=>{})},[e,t,n]),g=e.total>0?e.filled/e.total:0,_=e.failure?e.failure.title:e.total===0?`No Fields Found`:g>=.8?`Fill Complete`:g>=.5?`Partially Filled`:`Fill Issues`,v=e.total>0?e.filled/e.total*100:0,y=e.failure?100:e.total>0?e.failed/e.total*100:0,x=e.total>0?e.skipped/e.total*100:0,S=(0,l.useMemo)(()=>({failed:t.filter(e=>e.status===`failed`),filled:t.filter(e=>e.status===`filled`),skipped:t.filter(e=>e.status===`skipped`)}),[t]),C=t.length>0;return(0,d.jsxs)(i.div,{...m,children:[(0,d.jsxs)(`div`,{className:`ov-pad`,style:{paddingBottom:12},children:[(0,d.jsxs)(`div`,{className:`ov-row-between`,style:{alignItems:`flex-end`,marginBottom:10},children:[(0,d.jsxs)(`div`,{style:{minWidth:0,flex:1},children:[(0,d.jsx)(i.div,{className:`ov-label`,initial:{opacity:0,x:-8},animate:{opacity:1,x:0},transition:{duration:.3,delay:.1,ease:p},children:_}),(0,d.jsx)(i.div,{className:`ov-result-title`,initial:{opacity:0,x:-12},animate:{opacity:1,x:0},transition:{duration:.35,delay:.15,ease:p},children:e.failure?e.failure.message:`Application Parsed.`})]}),(0,d.jsxs)(i.div,{className:`ov-result-count`,initial:{opacity:0,scale:.8},animate:{opacity:1,scale:1},transition:{type:`spring`,stiffness:500,damping:25,delay:.2},children:[e.failure?`!`:e.filled,!e.failure&&(0,d.jsxs)(`span`,{className:`ov-dim`,children:[`/`,e.total,` fields`]}),!e.failure&&g>=1&&(0,d.jsx)(E,{})]})]}),(0,d.jsxs)(`div`,{className:`ov-bar-track`,children:[!e.failure&&e.filled>0&&(0,d.jsx)(i.div,{className:`ov-bar-seg ov-green`,initial:{width:0},animate:{width:`${v}%`},transition:{duration:.6,ease:p,delay:.25}}),(e.failure||e.failed>0)&&(0,d.jsx)(i.div,{className:`ov-bar-seg ov-red`,initial:{width:0},animate:{width:`${y}%`},transition:{duration:.6,ease:p,delay:.35}}),!e.failure&&e.skipped>0&&(0,d.jsx)(i.div,{className:`ov-bar-seg ov-amber`,initial:{width:0},animate:{width:`${x}%`},transition:{duration:.6,ease:p,delay:.45}})]})]}),C&&(0,d.jsx)(i.div,{className:`ov-pad`,style:{paddingTop:0,paddingBottom:12},initial:{opacity:0},animate:{opacity:1},transition:{duration:.3,delay:.5},children:(0,d.jsxs)(`button`,{className:`ov-log-btn`,onClick:o,children:[(0,d.jsx)(`span`,{children:a?`Hide Log`:`View Log`}),(0,d.jsx)(i.div,{animate:{rotate:a?180:0},transition:{duration:.25},style:{display:`flex`},children:(0,d.jsx)(F,{})})]})}),(0,d.jsx)(r,{children:a&&C&&(0,d.jsxs)(i.div,{className:`ov-log-panel`,initial:{height:0,opacity:0},animate:{height:`auto`,opacity:1},exit:{height:0,opacity:0},transition:{duration:.25,ease:p},children:[(0,d.jsx)(`div`,{className:`ov-log-panel-head`,children:(0,d.jsxs)(`button`,{type:`button`,className:`ov-copy-btn`,onClick:h,children:[u?(0,d.jsx)(P,{}):(0,d.jsx)(N,{}),(0,d.jsx)(`span`,{children:u?`Copied`:`Copy`})]})}),(0,d.jsxs)(`div`,{className:`ov-log-scroll`,children:[S.failed.length>0&&(0,d.jsx)(b,{label:`Failed`,items:S.failed,color:`red`}),S.skipped.length>0&&(0,d.jsx)(b,{label:`Skipped`,items:S.skipped,color:`amber`}),S.filled.length>0&&(0,d.jsx)(b,{label:`Filled`,items:S.filled,color:`green`,onMore:c})]})]})})]})}function b({label:e,items:t,color:n,onMore:r}){let a=t.slice(0,h),o=t.length-a.length,s=n===`green`?`ov-dot-green`:n===`amber`?`ov-dot-amber`:`ov-dot-red`;return(0,d.jsxs)(`div`,{className:`ov-log-group`,children:[(0,d.jsxs)(i.div,{className:`ov-log-group-head`,initial:{opacity:0,x:-6},animate:{opacity:1,x:0},transition:{duration:.2},children:[(0,d.jsx)(`div`,{className:`ov-dot ${s}`}),(0,d.jsx)(`span`,{className:`ov-log-group-name`,children:e}),(0,d.jsx)(`span`,{className:`ov-log-group-count`,children:t.length})]}),a.map((e,t)=>(0,d.jsx)(i.div,{initial:{opacity:0,y:4},animate:{opacity:1,y:0},transition:{duration:.15,delay:t*.03},children:(0,d.jsx)(x,{item:e})},`${e.field}-${t}`)),o>0&&(0,d.jsx)(i.div,{initial:{opacity:0},animate:{opacity:1},transition:{duration:.2,delay:a.length*.03},children:(0,d.jsxs)(`button`,{className:`ov-log-more`,onClick:r,children:[`+`,o,` more — open Side Panel`]})})]})}function x({item:e}){let t=e.status===`filled`?e.value||``:e.status===`failed`?S(e.failReason)||`Failed`:S(e.skipReason)||`Skipped`;return(0,d.jsxs)(`div`,{className:`ov-log-item`,title:`${e.field}: ${t}`,children:[(0,d.jsxs)(`div`,{className:`ov-log-item-top`,children:[(0,d.jsx)(`span`,{className:`ov-log-item-field`,children:e.field}),e.source===`ml`&&e.confidence!=null&&(0,d.jsx)(`span`,{className:`ov-tag ${e.confidence>=.9?`ov-tag-green`:`ov-tag-amber`}`,children:`ML`}),e.source===`answer-bank`&&(0,d.jsx)(`span`,{className:`ov-tag`,children:`AB`})]}),t&&(0,d.jsx)(`div`,{className:`ov-log-item-detail ${e.status===`filled`?``:`muted`}`,children:t})]})}function S(e){return e?e.replace(/-/g,` `).replace(/^./,e=>e.toUpperCase()):``}var C=[`#10B981`,`#F59E0B`,`#3B82F6`,`#8B5CF6`,`#EC4899`,`#F97316`];function w(){return Array.from({length:20},(e,t)=>{let n=t/20*Math.PI*2+(Math.random()-.5)*.5,r=30+Math.random()*50;return{id:t,x:Math.cos(n)*r,y:Math.sin(n)*r-20,rotate:Math.random()*540-270,color:C[t%C.length],width:Math.random()>.5?6:4,height:Math.random()>.5?3:6,delay:Math.random()*.2}})}var T=w();function E(){return(0,d.jsx)(`div`,{style:{position:`absolute`,inset:0,pointerEvents:`none`,overflow:`visible`,zIndex:10},children:T.map(e=>(0,d.jsx)(i.div,{style:{position:`absolute`,top:`50%`,left:`50%`,width:e.width,height:e.height,borderRadius:1,background:e.color},initial:{x:0,y:0,opacity:1,scale:1.5},animate:{x:e.x,y:e.y,opacity:0,scale:.5,rotate:e.rotate},transition:{duration:1,delay:e.delay,ease:[.2,.8,.4,1]}},e.id))})}function D(){return(0,d.jsxs)(`svg`,{width:`13`,height:`13`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,strokeWidth:`2`,strokeLinecap:`round`,strokeLinejoin:`round`,children:[(0,d.jsx)(`circle`,{cx:`12`,cy:`12`,r:`4`}),(0,d.jsx)(`path`,{d:`M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41`})]})}function O(){return(0,d.jsx)(`svg`,{width:`13`,height:`13`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,strokeWidth:`2`,strokeLinecap:`round`,strokeLinejoin:`round`,children:(0,d.jsx)(`path`,{d:`M21 12.79A9 9 0 1111.21 3 7 7 0 0021 12.79z`})})}function k(){return(0,d.jsxs)(`svg`,{width:`16`,height:`16`,viewBox:`260 260 480 480`,fill:`none`,"aria-hidden":!0,children:[(0,d.jsx)(`path`,{d:`M614.38 461.98l-.3-45.33-62.88 61.92c-30.06 29.61-76.98 25.91-106.34-3.25l-59.57-59.18-.14 151.81c-.02 14.7-10.53 25.85-25.06 27.67-12.03 1.5-29.79-7.39-29.82-22.7l-.38-226.54c-.02-11.16 7.68-19.68 15.66-23.43 10.34-4.86 22.33-3.92 30.67 4.33l115.11 113.73c6.34 6.26 17.14.38 22-4.45l109.65-108.75c8.1-8.04 20.24-9.57 30.53-5.23 8.13 3.43 16.51 12.86 16.51 23.81l.06 115.42-55.72.18Z`,fill:`#4a4035`}),(0,d.jsx)(`path`,{d:`M603.96 678.99l-191.77-.02c-9.11 0-17.23-12.45-11.95-24.2 2.14-4.76 6.53-8.85 12.64-8.85l190.14.13c8.26 0 13.59 8.3 14.12 14.85.7 8.6-4.03 15.76-13.18 18.1Z`,fill:`#dfd2c3`}),(0,d.jsx)(`path`,{d:`M603.86 614.87H434.55c-3.83.01-7.25-2.01-9.4-4.71-5.24-6.57-5.55-15.7-.63-22.6 1.87-2.62 5.37-5.67 9.15-5.67l170.02-.03c8.76 1.71 13.66 8.83 13.45 16.95-.11 7.64-4.72 14.31-13.29 16.07Z`,fill:`#dfd2c3`}),(0,d.jsx)(`path`,{d:`M600.01 550.85l-142.92-.08c-1.58 0-3.66-1.31-4.23-2.27-.64-1.1-.8-3.74-.01-5.02 6.26-10.13 15.34-24.15 27.03-25.88l123.72.05c9.26 1.82 14.37 9.83 13.5 18.33-.66 8.86-7.33 14.88-17.09 14.87Z`,fill:`#dfd2c3`}),(0,d.jsx)(`path`,{d:`M668.68 598.38a17.53 17.53 0 1 1-35.06 0 17.53 17.53 0 0 1 35.06 0ZM668.68 662.47a17.53 17.53 0 1 1-35.06 0 17.53 17.53 0 0 1 35.06 0ZM668.64 534.22a17.53 17.53 0 1 1-35.06 0 17.53 17.53 0 0 1 35.06 0Z`,fill:`currentColor`})]})}function A(){return(0,d.jsxs)(`svg`,{width:`16`,height:`16`,viewBox:`0 0 16 16`,fill:`none`,children:[(0,d.jsx)(`circle`,{cx:`8`,cy:`8`,r:`6`,stroke:`currentColor`,strokeWidth:`2`,opacity:`0.15`}),(0,d.jsx)(`path`,{d:`M14 8a6 6 0 00-6-6`,stroke:`currentColor`,strokeWidth:`2`,strokeLinecap:`round`})]})}function j(){return(0,d.jsx)(`svg`,{width:`12`,height:`12`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,strokeWidth:`2`,strokeLinecap:`round`,strokeLinejoin:`round`,children:(0,d.jsx)(`path`,{d:`M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7`})})}function M(){return(0,d.jsx)(`svg`,{width:`13`,height:`13`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,strokeWidth:`2`,strokeLinecap:`round`,strokeLinejoin:`round`,children:(0,d.jsx)(`path`,{d:`M18 6L6 18M6 6l12 12`})})}function N(){return(0,d.jsxs)(`svg`,{width:`10`,height:`10`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,strokeWidth:`2`,strokeLinecap:`round`,strokeLinejoin:`round`,children:[(0,d.jsx)(`rect`,{x:`9`,y:`9`,width:`13`,height:`13`,rx:`2`,ry:`2`}),(0,d.jsx)(`path`,{d:`M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1`})]})}function P(){return(0,d.jsx)(`svg`,{width:`10`,height:`10`,viewBox:`0 0 24 24`,fill:`none`,stroke:`#16a34a`,strokeWidth:`2.5`,strokeLinecap:`round`,strokeLinejoin:`round`,children:(0,d.jsx)(`path`,{d:`M20 6L9 17l-5-5`})})}function F(){return(0,d.jsx)(`svg`,{width:`10`,height:`10`,viewBox:`0 0 24 24`,fill:`none`,stroke:`currentColor`,strokeWidth:`2.5`,strokeLinecap:`round`,strokeLinejoin:`round`,children:(0,d.jsx)(`path`,{d:`M6 9l6 6 6-6`})})}var I=`mira_settings`,L=8e3,R=class{host;shadow;reactRoot;isDark=!1;state={visible:!1,phase:null,result:null,logs:[],pageUrl:``,timerActive:!1,timerPaused:!1,isDark:!1};dismissTimer=null;timerStartedAt=0;timerElapsed=0;cleanupFns=[];constructor(){let e=document.getElementById(`__mira-overlay-host`);e&&e.remove(),this.host=document.createElement(`div`),this.host.id=`__mira-overlay-host`,this.shadow=this.host.attachShadow({mode:`closed`});let t=document.createElement(`style`);t.textContent=u(),this.shadow.appendChild(t);let n=document.createElement(`div`);this.shadow.appendChild(n),this.reactRoot=(0,c.createRoot)(n),document.documentElement.appendChild(this.host),document.documentElement.setAttribute(`data-mira-overlay`,`1`),chrome.storage.local.get(a).then(e=>{this.isDark=e[a]===`dark`,this.state={...this.state,isDark:this.isDark},this.render()});let r=(e,t)=>{t===`local`&&e.mira_theme&&(this.isDark=e[a].newValue===`dark`,this.state={...this.state,isDark:this.isDark},this.render())};chrome.storage.onChanged.addListener(r),this.cleanupFns.push(()=>chrome.storage.onChanged.removeListener(r));let i=()=>this.destroy();window.addEventListener(`beforeunload`,i),this.cleanupFns.push(()=>window.removeEventListener(`beforeunload`,i)),this.render()}show(e){this.clearDismissTimer(),this.ensureAttached(),this.state={...this.state,visible:!0,phase:e,result:null,logs:[],pageUrl:window.location.href,timerActive:!1,timerPaused:!1,isDark:this.isDark},this.render()}showResult(e,t){this.clearDismissTimer(),this.ensureAttached(),this.timerStartedAt=Date.now(),this.timerElapsed=0,this.state={...this.state,visible:!0,phase:null,result:e,logs:t??[],pageUrl:window.location.href,timerActive:!0,timerPaused:!1,isDark:this.isDark},this.render(),chrome.storage.local.get(I).then(e=>{let t=e[I]??null,n=t&&`overlayDismissMs`in t?t.overlayDismissMs:L;if(n==null){this.state={...this.state,timerActive:!1},this.render();return}this.dismissTimer=setTimeout(()=>this.dismiss(),n)})}dismiss(){this.clearDismissTimer(),this.state={...this.state,visible:!1,timerActive:!1},this.render()}destroy(){this.clearDismissTimer(),this.reactRoot.unmount();for(let e of this.cleanupFns)e();this.cleanupFns=[],this.host.remove(),document.documentElement.removeAttribute(`data-mira-overlay`)}render(){this.reactRoot.render((0,l.createElement)(g,{state:this.state,onDismiss:()=>this.dismiss(),onPauseDismiss:()=>{this.clearDismissTimer(),this.timerElapsed+=Date.now()-this.timerStartedAt,this.state={...this.state,timerPaused:!0},this.render()},onResumeDismiss:()=>{if(!this.state.timerActive||this.state.phase)return;let e=Math.max(1e3,L-this.timerElapsed);this.timerStartedAt=Date.now(),this.state={...this.state,timerPaused:!1},this.render(),this.dismissTimer=setTimeout(()=>this.dismiss(),e)},onOpenPanel:()=>{chrome.runtime.sendMessage({type:`OPEN_SIDE_PANEL`}).catch(()=>{})},onToggleTheme:()=>{this.isDark=!this.isDark,this.state={...this.state,isDark:this.isDark},chrome.storage.local.set({[a]:this.isDark?`dark`:`light`}),this.render()}}))}ensureAttached(){this.host.isConnected||document.documentElement.appendChild(this.host)}clearDismissTimer(){this.dismissTimer&&=(clearTimeout(this.dismissTimer),null)}};export{R as FillOverlay};