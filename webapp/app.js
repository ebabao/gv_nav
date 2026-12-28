const UP="#d93025",DOWN="#0f9d58",GOLD="#b8860b",NAVY="#132a4a",MUT="#6b7a8c";
const pct=(x,d=1)=>(x*100).toFixed(d)+"%";
const nf=(x,d=2)=>Number(x).toFixed(d);
const cls=x=>x>0?"up":(x<0?"down":"flat");

const STRATS={
  blend:{name:"组合版V4·过热熔断",short:"组合版V4",color:UP},
  aggressive:{name:"副引擎V4·积极版",short:"副引擎V4",color:"#2c5282"},
  main:{name:"主引擎·研报对齐版",short:"主引擎",color:"#8a99ab"},
  premium:{name:"高配版·日频精准",short:"高配版",color:"#b8860b"},
  fifth:{name:"第五组合·四引擎等权补回版",short:"等权补回版",color:"#7048e8"}
};
const CUR={v:"blend"};
const KEYS=["blend","aggressive","main","premium","fifth"];

function cutRange(){
  const dates=D.dates, n=dates.length, last=dates[n-1];
  const r=document.querySelector("#range button.on").dataset.r;
  if(r==="all")return 0;
  let cut;
  if(r==="1m"){const d=new Date(last);d.setMonth(d.getMonth()-1);cut=d.toISOString().slice(0,10);}
  else if(r==="3m"){const d=new Date(last);d.setMonth(d.getMonth()-3);cut=d.toISOString().slice(0,10);}
  else if(r==="6m"){const d=new Date(last);d.setMonth(d.getMonth()-6);cut=d.toISOString().slice(0,10);}
  else if(r==="ytd"){cut=last.slice(0,4)+"-01-01";}
  else if(r==="1y"){const d=new Date(last);d.setFullYear(d.getFullYear()-1);cut=d.toISOString().slice(0,10);}
  else if(r==="3y"){const d=new Date(last);d.setFullYear(d.getFullYear()-3);cut=d.toISOString().slice(0,10);}
  let i=dates.findIndex(x=>x>=cut);return i<0?0:i;
}

function statsOf(nav){
  const n=nav.length,total=nav[n-1]/nav[0]-1,ann=Math.pow(nav[n-1]/nav[0],250/n)-1;
  const r=[];for(let i=1;i<n;i++)r.push(nav[i]/nav[i-1]-1);
  const mu=r.reduce((a,b)=>a+b,0)/r.length,sd=Math.sqrt(r.reduce((a,b)=>a+(b-mu)*(b-mu),0)/Math.max(1,r.length-1));
  let peak=nav[0],mdd=0;for(const v of nav){if(v>peak)peak=v;mdd=Math.min(mdd,v/peak-1);}
  const sharpe=sd>0?mu/sd*Math.sqrt(250):0,calmar=mdd<0?ann/Math.abs(mdd):0;
  return{total,ann,sharpe,mdd,calmar};
}

const eqChart=echarts.init(document.getElementById("eqChart"));
function renderEquity(){
  const i=cutRange(),dates=D.dates.slice(i);
  const bases={};KEYS.forEach(k=>bases[k]=D.nav[k][i]);
  const seriesData={};KEYS.forEach(k=>seriesData[k]=dates.map((_,j)=>D.nav[k][i+j]/bases[k]));
  const st=statsOf(seriesData[CUR.v]);
  document.getElementById("rangeMeta").textContent=dates[0]+" ~ "+dates[dates.length-1]+" · "+dates.length+" 交易日";
  eqChart.setOption({
    backgroundColor:"transparent",
    tooltip:{trigger:"axis",backgroundColor:"#101b30",borderColor:"#2a4d7d",textStyle:{color:"#fff"},
      formatter:ps=>{let s=ps[0].axisValue+"<br>";ps.forEach(p=>s+=p.marker+p.seriesName+"："+nf(p.value,3)+"<br>");return s;}},
    legend:{data:KEYS.map(k=>STRATS[k].short),top:0,textStyle:{color:MUT}},
    grid:{left:56,right:18,top:34,bottom:24},
    xAxis:{type:"category",data:dates,axisLine:{lineStyle:{color:"#dde4ec"}},axisLabel:{color:MUT}},
    yAxis:{type:"value",scale:true,axisLine:{lineStyle:{color:"#dde4ec"}},axisLabel:{color:MUT,formatter:v=>nf(v,2)},
      splitLine:{lineStyle:{color:"#eef1f5"}}},
    series:KEYS.map(k=>({name:STRATS[k].short,type:"line",data:seriesData[k],symbol:"none",
      lineStyle:{width:k===CUR.v?2.4:1.4,color:STRATS[k].color},
      itemStyle:{color:STRATS[k].color},
      areaStyle:k===CUR.v?{color:"rgba(217,48,37,.06)"}:undefined}))
  },true);
  document.getElementById("eqStats").innerHTML=KEYS.map(k=>{
    const s=statsOf(seriesData[k]);
    return `<div><span>${STRATS[k].short}</span><b class="${cls(s.total)}">${pct(s.total)}</b></div>`;
  }).join("")+
  `<div><span>当前策略夏普</span><b class="${st.sharpe>=1?"up":"flat"}">${nf(st.sharpe)}</b></div>`;
}

// 补回效果对比：把主引擎/组合版/等权补回版三条净值按区间首点归一化叠加, 直观展示补回幅度。
const cmpChart=echarts.init(document.getElementById("cmpChart"));
const CMP_KEYS=["main","blend","fifth"];
function renderCompare(){
  const i=cutRange(),dates=D.dates.slice(i);
  const seriesData={};CMP_KEYS.forEach(k=>{
    const b=D.nav[k][i];seriesData[k]=dates.map((_,j)=>D.nav[k][i+j]/b);
  });
  cmpChart.setOption({
    backgroundColor:"transparent",
    tooltip:{trigger:"axis",backgroundColor:"#101b30",borderColor:"#2a4d7d",textStyle:{color:"#fff"},
      formatter:ps=>{let s=ps[0].axisValue+"<br>";ps.forEach(p=>s+=p.marker+p.seriesName+"："+nf(p.value,3)+"<br>");return s;}},
    legend:{data:CMP_KEYS.map(k=>STRATS[k].short),top:0,textStyle:{color:MUT}},
    grid:{left:56,right:18,top:34,bottom:24},
    xAxis:{type:"category",data:dates,axisLine:{lineStyle:{color:"#dde4ec"}},axisLabel:{color:MUT}},
    yAxis:{type:"value",scale:true,axisLine:{lineStyle:{color:"#dde4ec"}},axisLabel:{color:MUT,formatter:v=>nf(v,2)},
      splitLine:{lineStyle:{color:"#eef1f5"}}},
    series:CMP_KEYS.map(k=>({name:STRATS[k].short,type:"line",data:seriesData[k],symbol:"none",
      lineStyle:{width:k==="fifth"?2.6:1.4,color:STRATS[k].color,type:k==="main"?"dashed":"solid"},
      itemStyle:{color:STRATS[k].color},
      areaStyle:k==="fifth"?{color:"rgba(112,72,232,.08)"}:undefined}))
  },true);
  const sm=statsOf(seriesData.main),sb=statsOf(seriesData.blend),sf=statsOf(seriesData.fifth);
  document.getElementById("cmpStats").innerHTML=
    `<div><span>主引擎 年化</span><b>${pct(sm.ann)}</b></div>`+
    `<div><span>组合版 年化</span><b>${pct(sb.ann)}</b></div>`+
    `<div><span>等权补回版 年化</span><b class="${cls(sf.ann)}">${pct(sf.ann)}</b></div>`+
    `<div><span>补回版 最大回撤</span><b class="down">${pct(sf.mdd)}</b></div>`+
    `<div><span>补回版 夏普</span><b class="${sf.sharpe>=1?"up":""}">${nf(sf.sharpe)}</b></div>`+
    `<div><span>较主引擎年化提升</span><b class="${cls(sf.ann-sm.ann)}">${((sf.ann-sm.ann)*100).toFixed(1)}pp</b></div>`;
}

function monthlyWinrate(key){
  let win=0,tot=0;const H=D.heat[key]||{};
  Object.values(H).forEach(a=>Object.values(a).forEach(v=>{if(v!==null&&v!==undefined){tot++;if(v>0)win++;}}));
  return tot>0?win/tot:0;
}

function renderKpis(){
  const full=statsOf(D.nav[CUR.v]);
  const wr=monthlyWinrate(CUR.v);
  const k=[
    ["累计收益",pct(full.total),"hl",cls(full.total)],
    ["年化收益",pct(full.ann),"",cls(full.ann)],
    ["最大回撤",pct(full.mdd),"","down"],
    ["夏普比率",nf(full.sharpe),"",full.sharpe>=1?"up":""],
    ["卡玛比率",nf(full.calmar),"",full.calmar>=1?"up":""],
    ["月度胜率",pct(wr),"",wr>=0.5?"up":""]
  ];
  document.getElementById("kpis").innerHTML=k.map(x=>`<div class="kpi ${x[2]}"><div class="k">${x[0]}</div><div class="v ${x[3]}">${x[1]}</div></div>`).join("");
  const S=STRATS[CUR.v];
  document.getElementById("basisNote").innerHTML=`<strong>${S.name}</strong>：成长腿=创业板ETF(159915)50%+科创50ETF(588000)50%，价值腿=红利低波ETF(512890) · 价格/成交额/资金流/融资/基本面/宏观九因子投票 · 严格无前视 T+1（信号截至 t-1 收盘，t 日执行）· 数据 ${D.dates[0]} ~ ${D.meta.end}（${D.meta.bars} 交易日）。`;
}

const ddChart=echarts.init(document.getElementById("ddChart"));
function renderPit(){
  const dates=D.dates, dd=D.dd;
  let mddIdx=0,mdd=0;for(let i=0;i<dd.length;i++){if(dd[i]<mdd){mdd=dd[i];mddIdx=i;}}
  let peakIdx=mddIdx;while(peakIdx>0&&dd[peakIdx]<-0.0005)peakIdx--;
  const fallDays=mddIdx-peakIdx;
  let recIdx=-1;for(let j=mddIdx+1;j<dd.length;j++){if(dd[j]>=-0.0005){recIdx=j;break;}}
  const recoverDays=recIdx>=0?recIdx-mddIdx:null;
  const pctD=x=>pct(x,1);
  ddChart.setOption({
    backgroundColor:"transparent",
    tooltip:{trigger:"axis",backgroundColor:"#101b30",borderColor:"#2a4d7d",textStyle:{color:"#fff"},
      formatter:ps=>ps[0].axisValue+"<br>"+ps[0].marker+"回撤："+pctD(ps[0].value)},
    grid:{left:56,right:18,top:12,bottom:24},
    xAxis:{type:"category",data:dates,axisLine:{lineStyle:{color:"#dde4ec"}},axisLabel:{color:MUT}},
    yAxis:{type:"value",max:0,axisLine:{lineStyle:{color:"#dde4ec"}},axisLabel:{color:MUT,formatter:v=>(v*100).toFixed(0)+"%"},
      splitLine:{lineStyle:{color:"#eef1f5"}}},
    series:[{name:"回撤",type:"line",data:dd,symbol:"none",lineStyle:{width:1.2,color:DOWN},
      itemStyle:{color:DOWN},areaStyle:{color:"rgba(15,157,88,.15)"}}]
  },true);
  document.getElementById("ddStats").innerHTML=[
    ["最深回撤",pctD(mdd),"down"],["下跌天数",fallDays+" 天",""],
    ["修复等待",recoverDays===null?"尚未修复":recoverDays+" 天",""],
    ["当前回撤",pctD(dd[dd.length-1]),cls(dd[dd.length-1])]
  ].map(k=>`<div><span>${k[0]}</span><b class="${k[2]}">${k[1]}</b></div>`).join("");
}

function renderHeat(){
  const H=D.heat[CUR.v]||{};
  const vals=[];Object.values(H).forEach(a=>Object.values(a).forEach(v=>{if(v!==null&&v!==undefined)vals.push(Math.abs(v));}));
  const mx=Math.max(...vals,0.0001);
  const col=v=>{if(v===null||v===undefined)return"background:#f7f9fc";const a=Math.min(1,Math.abs(v)/mx);
    return v>0?`background:rgba(217,48,37,${0.12+0.78*a})`:`background:rgba(15,157,88,${0.12+0.78*a})`;};
  let h='<div class="row"><div class="yl"></div>'+Array.from({length:12},(_,i)=>`<div class="hd">${i+1}月</div>`).join("")+"</div>";
  const years=Object.keys(H).sort();
  for(const y of years){
    const arr=H[y];
    h+='<div class="row"><div class="yl">'+y+'</div>'+Array.from({length:12},(_,m)=>{
      const v=arr[String(m+1)];
      const txt=(v===null||v===undefined)?"":pct(v,0),c=(v!==null&&v!==undefined&&Math.abs(v)>mx*0.5)?"#fff":"#334";
      return `<div class="cell" style="${col(v)};color:${c}" title="${txt}">${txt}</div>`;}).join("")+"</div>";
  }
  document.getElementById("heat").innerHTML=h;
}

function renderYear(){
  const byYear={};KEYS.forEach(k=>{(D.years[k]||[]).forEach(r=>{byYear[r.year]=byYear[r.year]||{};byYear[r.year][k]=r;});});
  const years=Object.keys(byYear).sort((a,b)=>Number(a)-Number(b));
  document.getElementById("yearBody").innerHTML=years.map(y=>{
    const b=byYear[y],r=b.blend||{},ag=b.aggressive||{},m=b.main||{},p=b.premium||{},f=b.fifth||{};
    const excess=(r.ret||0)-(m.ret||0);
    const fexcess=(f.ret||0)-(m.ret||0);
    const c=x=>cls(x);
    return `<tr><td>${y}</td>
      <td class="${c(r.ret)}"><b>${pct(r.ret)}</b></td>
      <td class="${c(ag.ret)}">${pct(ag.ret)}</td>
      <td class="${c(m.ret)}">${pct(m.ret)}</td>
      <td class="${c(p.ret)}">${pct(p.ret)}</td>
      <td class="${c(f.ret)}"><b>${pct(f.ret)}</b></td>
      <td class="${c(excess)}">${pct(excess)}</td>
      <td class="${c(fexcess)}">${pct(fexcess)}</td>
      <td class="down">${pct(r.mdd)}</td>
      <td class="${c(r.sharpe)}">${nf(r.sharpe)}</td>
      <td>${nf(r.calmar)}</td></tr>`;}).join("");
}

function renderSignal(){
  const S=D.signal;
  document.getElementById("signalAsOf").textContent='截至 '+S.as_of+' 收盘 · 下一交易日执行';
  const bull=(S.market||S.regime||"").indexOf("牛")>=0;
  document.getElementById("sigMarket").innerHTML=
    '<span class="mkt '+(bull?"bull":"bear")+'">'+(S.market||S.regime)+'</span>'+
    '<span class="sep">|</span><span>当前建议：<b>'+(bull?"进攻，抓成长":"防御，守价值")+'</b></span>'+
    (S.hot_fuse_active?'<span class="pill warn">过热熔断生效中（仓位降至30%）</span>':'');

  const eng=S.engines||{};
  const order=['main','blend','premium','fifth','aggressive'];
  document.getElementById("signalCard").innerHTML=order.map(k=>{
    const e=eng[k]; if(!e)return '';
    const w=e.growth_weight||0;
    const actCls=w>=0.95?'buy-growth':(w<=0.05?'buy-value':'mix');
    const chg=e.last_change?('<b>'+e.last_change+'</b>（已持有 '+e.hold_days+' 个交易日）'):'—';
    return '<div class="sigcard">'+
      (k==='blend'&&S.hot_fuse_active?'<span class="sc-fuse">熔断中</span>':'')+
      '<div class="sc-hd"><span class="sc-name">'+e.name+'</span>'+
        '<span class="sc-act '+actCls+'">'+e.action+'</span></div>'+
      '<div class="sc-target">'+e.target+'</div>'+
      '<div class="sc-bar"><i style="width:'+(w*100).toFixed(1)+'%"></i><i class="v" style="width:'+((1-w)*100).toFixed(1)+'%"></i></div>'+
      '<div class="sc-legend"><span>成长 '+(w*100).toFixed(0)+'%</span><span>价值 '+((1-w)*100).toFixed(0)+'%</span></div>'+
      '<div class="sc-meta">上次调仓：'+chg+'<br>'+e.note+'</div>'+
    '</div>';
  }).join('');
  document.getElementById("sigNote").innerHTML='<b>怎么读</b>：每个引擎/组合给出「下一交易日该买什么」——成长=创业板ETF(159915)+科创50ETF(588000)，价值=红利低波ETF(512890)。'+
    '仓位条从左到右为成长/价值占比；「上次调仓」显示最近一次换仓日期与已持有天数。四个引擎信号各自独立计算，等权补回版为四者仓位的均值（非独立策略）；严格 T+1（信号截至当日收盘、次日执行、不偷看未来）。';

  const hf=S.hot_fuse_dates||[];
  document.getElementById("hotFuse").innerHTML=(hf.length
    ? '<div class="pills">'+hf.map(d=>'<span class="pill warn">熔断 <b>'+d+'</b></span>').join("")+'</div>' : '')+
    '<div class="note">过热熔断：市场短期极端过热时强制降杠杆，冷却期满自动恢复。2021年以来回测区间触发 '+ (S.hot_fuse_count??hf.length) +' 次；当前是否处于熔断期见上方组合版信号卡。</div>';
}

function renderCleanAudit(){
  const C=D.meta.clean||{}, assets=C.assets||{};
  const names={etf_cyb:'创业板ETF 159915',etf_kc50:'科创50ETF 588000',etf_div:'红利低波ETF 512890',hs300:'沪深300指数'};
  const rows=Object.keys(names).map(k=>{
    const a=assets[k]; if(!a)return '';
    const sus=(a.suspension_fills_in_backtest||[]).join('、')||'无';
    return '<tr><td><b>'+names[k]+'</b></td><td>'+(a.actions||[]).map(x=>x.ratio+'拆分(×'+x.factor+')').join('')+'</td>'+
      '<td>'+sus+'</td><td>'+(a.min_daily_ret*100).toFixed(2)+'% ~ '+(a.max_daily_ret*100).toFixed(2)+'%</td>'+
      '<td class="'+(a.pass?'up':'down')+'">'+(a.pass?'通过':'未通过')+'</td></tr>';
  }).join('');
  document.getElementById('cleanAudit').innerHTML=
    '<div class="note">清洗总判定：<b class="'+(C.all_pass?'up':'down')+'">'+(C.all_pass?'全部通过':'存在异常')+'</b>（区间 '+C.expected_first_trade_date+' ~ '+C.last_trade_date+'，原始 CSV 不改写、清洗纯函数幂等）。</div>'+
    '<div class="tw" style="margin-top:8px"><table><thead><tr><th>标的</th><th>份额拆分复权</th><th>官方停牌日价格延续</th><th>2021后单日涨跌范围</th><th>审计</th></tr></thead><tbody>'+rows+'</tbody></table></div>'+
    '<ul style="margin-top:8px">'+(C.rules||[]).map(r=>'<li>'+r+'</li>').join('')+'</ul>';
}

function renderFlow(){
  const F=D.flow||{}, rows=F.rows||[];
  document.getElementById('flowCount').textContent='最近 '+Math.min(20,rows.length)+' 条 / 共 '+rows.length+' 条';
  const p0=x=>pct(x||0,0);
  document.getElementById('flowBody').innerHTML=rows.slice(0,20).map(r=>{
    const up=(r.to_g||0)>(r.from_g||0);
    const eng='eng-'+r.engine;
    return '<tr><td>'+r.date+'</td><td class="'+eng+'">'+r.engine_name+'</td>'+
      '<td class="'+(up?'up':'down')+'">'+r.action+'</td>'+
      '<td>'+p0(r.from_g)+' → <b>'+p0(r.to_g)+'</b></td>'+
      '<td class="desc">'+r.target+'</td></tr>';
  }).join('')||'<tr><td colspan="5" class="rb-empty">暂无调仓流水</td></tr>';
}

function downloadFlow(){
  const F=D.flow||{}, rows=F.rows||[];
  const head=['日期','引擎','调仓动作','成长仓位(前)','成长仓位(后)','价值仓位(后)','目标持仓'];
  const q=v=>'"'+String(v==null?'':v).replace(/"/g,'""')+'"';
  const lines=[head.map(q).join(',')];
  rows.forEach(r=>lines.push([r.date,r.engine_name,r.action,pct(r.from_g,0),pct(r.to_g,0),pct(1-r.to_g,0),r.target].map(q).join(',')));
  const blob=new Blob(['\ufeff'+lines.join('\r\n')],{type:'text/csv;charset=utf-8'});
  const url=URL.createObjectURL(blob);
  const a=document.createElement('a');a.href=url;a.download='调仓流水_'+(F.as_of||'')+'.csv';
  document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),0);
}

function renderFactor(){
  const F=D.factor||{}, fs=F.factors||[];
  if(!fs.length){document.getElementById('factorBody').innerHTML='<tr><td colspan="10" class="rb-empty">因子数据加载中或暂不可用</td></tr>';return;}
  document.getElementById('factorAsOf').textContent='截至 '+(F.as_of||'—')+' · 与主引擎同源';
  const bull=fs.filter(x=>x.score>0).length, bear=fs.filter(x=>x.score<0).length, neu=fs.filter(x=>x.score===0).length;
  const acc=F.overall_accuracy??'—';
  document.getElementById('facKpis').innerHTML=
    '<div class="fac-kpi"><div class="k">综合抓取准确率</div><div class="v '+(acc>=90?'up':(acc>=75?'':'down'))+'">'+acc+'<small>%</small></div></div>'+
    '<div class="fac-kpi"><div class="k">看多成长 (+1)</div><div class="v up">'+bull+'<small> / '+fs.length+' 因子</small></div></div>'+
    '<div class="fac-kpi"><div class="k">看多价值 (-1)</div><div class="v down">'+bear+'<small> / '+fs.length+' 因子</small></div></div>'+
    '<div class="fac-kpi"><div class="k">无明确信号 (0)</div><div class="v">'+neu+'<small> 因子</small></div></div>';
  document.getElementById('facNote').innerHTML='多空票数：<b class="up">'+bull+' 票成长</b> vs <b class="down">'+bear+' 票价值</b>'+
    '（中性 '+neu+' 票不参与投票）。主引擎（研报对齐版）对九因子<b>等权平均取符号</b>，1周确认后直接得到仓位，不设价格动量闸门、不用 MA40 趋势过滤。'+
    '抓取口径：'+(F.method||'—');
  const badge=x=>{const c=x==='忠实复刻'?'faith':(x==='真实补齐'?'real':'proxy');return '<span class="fac-badge '+c+'">'+x+'</span>';};
  document.getElementById('factorBody').innerHTML=fs.map(x=>{
    const sc=x.score>0?'g':(x.score<0?'v':'n');
    const st=x.score>0?'看多成长':(x.score<0?'看多价值':'中性');
    const a=x.accuracy??0, low=a<75;
    return '<tr class="fac-tb"><td><b>'+x.name+'</b></td>'+
      '<td><span class="fac-score '+sc+'">'+(x.score>0?'+1':(x.score<0?'-1':'0'))+'</span></td>'+
      '<td class="'+sc+'">'+st+'</td>'+
      '<td>'+badge(x.status)+'</td>'+
      '<td class="fac-rule">'+x.rule+'</td>'+
      '<td class="fac-src">'+x.src+'</td>'+
      '<td class="fac-src">'+x.coverage+'%</td>'+
      '<td class="fac-src">'+x.flips+'</td>'+
      '<td class="fac-src">'+(x.latest||'—')+'</td>'+
      '<td><div class="fac-acc"><div class="bar"><i class="'+(low?'low':'')+'" style="width:'+a+'%"></i></div><b>'+a+'%</b></div></td></tr>';
  }).join('');
}

function renderAudit(){
  const runs=(D.audit&&D.audit.runs)||[];
  document.getElementById("auditCount").textContent='共 '+runs.length+' 条 · 最近在前';
  document.getElementById("auditBody").innerHTML=runs.slice(0,10).map(r=>{
    const stCls=r.status==='ok'?'up':(r.status==='fallback'?'down':'flat');
    return `<tr><td>${r.run_id}</td><td class="${stCls}">${r.status}</td><td>${r.data_fp||'—'}</td><td>${r.as_of||'—'}</td><td>${r.steps??'—'}</td><td class="desc">${r.reason||'—'}</td></tr>`;
  }).join("")||( '<tr><td colspan="6" class="rb-empty">暂无审计记录</td></tr>');
}

function renderAbout(){
  document.getElementById("aboutBody").innerHTML=
    '<p><strong>'+D.meta.name+'</strong>：'+D.meta.price_convention+'。</p>'+
    '<p>成长/价值两腿周频轮动：T 日收盘产生信号、T+1 执行，严格零前视。主引擎（研报对齐版）用九因子周频投票，并叠加沪深300系统性风险闸门（大盘深度回撤时强制价值避险，对标研报回撤口径）；副引擎V4 牛市满仓+连续动量仓位+成长腿强势集中；组合版V4 在副引擎之上叠加极端过热熔断。</p>'+
    '<h3>主引擎（研报对齐版） · 九因子打分逻辑</h3>'+
    '<p>每个因子打 <b>+1（看多成长）/ -1（看多价值）/ 0（无明确信号）</b>；0 视为无信号、不参与投票。月频/年度因子滞后1期映射到日频，避免未来函数。各因子规则如下（与主引擎同源，实时打分见「因子监控」页）：</p>'+
    '<ul>'+((D.factor&&D.factor.factors)||[]).map(x=>'<li><b>'+x.name+'</b>（'+x.status+'）：'+x.rule+'</li>').join('')+'</ul>'+
    '<h3>从打分到仓位</h3><ol>'+
    '<li><b>周频聚合</b>：日频因子取每周最后一个交易日，零值剔除不投票。</li>'+
    '<li><b>等权平均</b>：九因子取均值 <code>score</code>，符号 <code>sign(score)</code> 定方向（>+0 成长 / <0 价值）。主引擎用等权平均，不用动态赋权。</li>'+
    '<li><b>周频真实资金</b>：主力资金因子用东财周频超大单净流入（成长减价值），月频代理兜底，双源任一确认流入成长即投成长票——这是月频数据抹平、研报却能精准对齐的关键增量信息。</li>'+
    '<li><b>1周确认</b>：信号转向的次周一才执行（研报 4/10 信号→4/13 买入的节奏）。</li>'+
    '<li><b>系统性风险闸门</b>：沪深300 自250日高点回撤超25% → 强制价值避险，回撤收窄到5%内恢复成长投票。用于修复2015股灾期九因子（净利/固投/M1M2）失效、无法深度转价值的问题；因2026大盘回撤仅约23%未触发，故买卖点完全不变。周频收盘后计算、次周生效，无未来函数。</li>'+
    '<li><b>仓位映射 + T+1</b>：+1→成长仓位1，-1/0→价值仓位0，随后 shift(1)，信号截至当日收盘、次日执行。</li>'+
    '</ol>'+
    '<h3>高配版（日频精准） · 与主引擎的差异</h3>'+
    '<p>高配版与主引擎共用同一套九因子打分与沪深300系统性风险闸门，唯一区别在「从打分到仓位」的合成链条：主引擎用周频快照+1周确认，高配版改为 <b>日频等权平均 + MA5 平滑 + 连续5日确认</b>。这修复了周频尾点采样造成的信号/超额错位，方向命中率由约26%提升到约52%，ETF腿年化由约28%提升到约34%、回撤更小；代价是 2026 年调仓节点相对主引擎略有偏移。严格 T+1、无未来函数不变。</p>'+
    '<h3>风控机制</h3><ul>'+
    '<li><b>系统性风险闸门（主引擎）</b>：大盘（沪深300）自250日高点深度回撤超25%时强制价值避险，收窄至5%内恢复；周频收盘后计算、次周生效，无前视</li>'+
    '<li><b>cooldown 回撤断路器</b>：回撤超阈值进入冷却期强制避险</li>'+
    '<li><b>过热熔断</b>：20日涨幅>20% 且高位回撤加速时降至 30% 仓位 40 个交易日</li>'+
    '</ul>'+
    '<h3>第五组合（四引擎等权补回版） · 与主引擎的差异</h3>'+
    '<p>不新建策略逻辑：把主引擎、高配版、副引擎V4、组合版V4 五个口径中的<b>四个引擎每日真实成长仓位取等权平均</b>，再统一套用 ETF 成长腿（创业板50%+科创50）/价值腿（红利低波512890）。这是六维度改进实证中<b>唯一有效</b>的补回手段——无新增参数、无前视、样本外全区间稳健；主引擎及各引擎均不替换。缺点是等权后仓位连续变动、调仓次数增加，且结果依赖四引擎共同有效。严格 T+1 不变。</p>'+
    '<p class="note">'+D.meta.calc+'。</p>'+
    '<h3>回测区间与清洗结果（'+D.dates[0]+' ~ '+D.meta.end+'）</h3>'+
    '<p class="note">以下统计均只含 2021 年起的回测（2021 年前行情仅作指标预热，已完全剔除绩效与净值）：主引擎累计 '+pct(statsOf(D.nav.main).total)+'，副引擎V4 '+pct(statsOf(D.nav.aggressive).total)+'，组合版V4 '+pct(statsOf(D.nav.blend).total)+'，高配版 '+pct(statsOf(D.nav.premium).total)+'，等权补回版 '+pct(statsOf(D.nav.fifth).total)+'。价值腿在 2021 年后全程使用 512890 真实场内价格（已完成 1:2 份额拆分前复权），不再存在 2019 年前 ETF 未上市导致的 0 收益/无风险代理假设，亦不再含 2015 年股灾对全区间回撤的干扰。</p>';
}

async function loadData(){
  const base='data/';
  const opt={cache:'no-store'};
  const [meta,nav,mon,yr,sig,dd,audit,flow,factor]=await Promise.all([
    fetch(base+'meta.json',opt).then(r=>r.json()),
    fetch(base+'nav.json',opt).then(r=>r.json()),
    fetch(base+'monthly.json',opt).then(r=>r.json()),
    fetch(base+'yearly.json',opt).then(r=>r.json()),
    fetch(base+'signal.json',opt).then(r=>r.json()),
    fetch(base+'drawdown.json',opt).then(r=>r.json()),
    fetch(base+'audit.json',opt).then(r=>r.json()).catch(()=>({runs:[]})),
    fetch(base+'flow.json',opt).then(r=>r.json()).catch(()=>({rows:[]})),
    fetch(base+'factor.json',opt).then(r=>r.json()).catch(()=>({factors:[]}))
  ]);
  D={meta,dates:nav.dates,nav:nav,heat:mon,years:yr,signal:sig,dd:dd.blend.map(x=>x.v),audit,flow,factor};
  // 同步状态：audit 最近一条
  const lastRun=(audit.runs&&audit.runs[0])||{};
  const stale=(()=>{if(!lastRun.run_id)return true;
    const t=new Date(lastRun.run_id.replace(/^(\d{4})(\d{2})(\d{2})T(\d{2}):(\d{2})(\d{2})$/,'$1-$2-$3T$4:$5:$6Z')).getTime();
    return (Date.now()-t)/3600000>26;})();
  const stateCls=(lastRun.status==='fallback'||stale)?'err':(lastRun.status==='skipped'?'warn':'ok');
  document.getElementById('syncPills').innerHTML=
    '<span class="pill ok">净值截至 <b>'+meta.as_of+'</b></span>'+
    '<span class="pill">交易日 <b>'+meta.bars+'</b></span>'+
    '<span class="pill">版本 <b>'+meta.version+'</b></span>'+
    '<span class="pill '+stateCls+'">同步 '+((lastRun.status||'—'))+(stateCls==='ok'?' OK':'')+'</span>';
  const live=document.getElementById('live');
  live.className='live '+(stateCls==='err'?'bad':(stateCls==='warn'?'warn':''));
  document.getElementById('liveText').textContent='每日同步 · '+meta.as_of;
  try{
    const full=statsOf(D.nav.blend);
    const f=statsOf(D.nav.fifth);
    document.getElementById('hb_sub').innerHTML='九因子投票 × 系统性风险闸门 × 高配版日频精准 × 四引擎等权补回版 '+meta.version+' —— 组合版累计 <b>'+pct(full.total)+
      '</b> · 年化 <b>'+pct(full.ann)+'</b> · 最大回撤 <b>'+pct(full.mdd)+'</b> ｜ 等权补回版年化 <b>'+pct(f.ann)+'</b> · 回撤 <b>'+pct(f.mdd)+'</b>';
  }catch(e){}
  renderKpis();renderEquity();renderCompare();renderPit();renderHeat();renderYear();renderSignal();renderCleanAudit();renderFlow();renderFactor();renderAudit();renderAbout();
}
let D=null;
document.getElementById('refreshBtn').addEventListener('click',loadData);
document.getElementById('flowDownload').addEventListener('click',downloadFlow);
document.querySelectorAll('#stratSeg button,#heatSeg button').forEach(b=>b.addEventListener('click',()=>{
  const seg=b.parentElement;
  seg.querySelectorAll('button').forEach(x=>x.classList.remove('on'));
  b.classList.add('on');
  CUR.v=b.dataset.s;
  renderKpis();renderHeat();
}));
document.querySelectorAll("#range button,#range2 button").forEach(b=>b.addEventListener("click",()=>{
  const r=b.dataset.r;
  // 两个区间按钮组联动：选中的档位在两组里同步高亮, cutRange() 仍以 #range 为准
  document.querySelectorAll("#range button,#range2 button").forEach(x=>{
    x.classList.toggle("on",x.dataset.r===r);
  });
  renderEquity();renderCompare();
}));
document.querySelectorAll(".navlinks a").forEach(a=>a.addEventListener("click",()=>{
  document.querySelectorAll(".navlinks a").forEach(x=>x.classList.remove("on"));a.classList.add("on");
}));
window.addEventListener('resize',()=>{try{eqChart.resize();}catch(e){}try{cmpChart.resize();}catch(e){}try{ddChart.resize();}catch(e){}});
loadData().catch(e=>{
  document.getElementById('syncPills').innerHTML='<span class="pill err">数据加载失败：'+e.message+'</span>';
  document.getElementById('live').className='live bad';
});
