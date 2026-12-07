const UP="#d93025",DOWN="#0f9d58",GOLD="#b8860b",NAVY="#132a4a",MUT="#6b7a8c";
const pct=(x,d=1)=>(x*100).toFixed(d)+"%";
const nf=(x,d=2)=>Number(x).toFixed(d);
const cls=x=>x>0?"up":(x<0?"down":"flat");

const STRATS={
  blend:{name:"组合版V4·过热熔断",short:"组合版V4",color:UP},
  aggressive:{name:"副引擎V4·积极版",short:"副引擎V4",color:"#2c5282"},
  main:{name:"主引擎·精准版",short:"主引擎",color:"#8a99ab"}
};
const CUR={v:"blend"};
const KEYS=["blend","aggressive","main"];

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
  document.getElementById("basisNote").innerHTML=`<strong>${S.name}</strong>：成长腿=创业板ETF(159915)50%+科创50ETF(588000)50%，价值腿=红利低波ETF(512890) · 价格/成交额/资金流/融资/基本面/宏观九因子投票 · 严格无前视 T+1（信号截至 t-1 收盘，t 日执行）· 数据 ${D.meta.start} ~ ${D.meta.end}（${D.meta.bars} 交易日）。`;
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
    const b=byYear[y],r=b.blend||{},ag=b.aggressive||{},m=b.main||{};
    const excess=(r.ret||0)-(m.ret||0);
    const c=x=>cls(x);
    return `<tr><td>${y}</td>
      <td class="${c(r.ret)}"><b>${pct(r.ret)}</b></td>
      <td class="${c(ag.ret)}">${pct(ag.ret)}</td>
      <td class="${c(m.ret)}">${pct(m.ret)}</td>
      <td class="${c(excess)}">${pct(excess)}</td>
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
  const order=['main','aggressive','blend'];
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
  document.getElementById("sigNote").innerHTML='<b>怎么读</b>：每个引擎给出「下一交易日该买什么」——成长=创业板ETF(159915)+科创50ETF(588000)，价值=红利低波ETF(512890)。'+
    '仓位条从左到右为成长/价值占比；「上次调仓」显示最近一次换仓日期与已持有天数。三引擎信号各自独立计算，严格 T+1（信号截至当日收盘、次日执行、不偷看未来）。';

  const hf=S.hot_fuse_dates||[];
  document.getElementById("hotFuse").innerHTML=hf.length
    ? '<div class="pills">'+hf.map(d=>'<span class="pill warn">熔断 <b>'+d+'</b></span>').join("")+'</div><div class="note">过热熔断：市场短期极端过热时强制降杠杆，冷却期满自动恢复。全区间触发 '+ (S.hot_fuse_count||hf.length) +' 次，参数邻域平坦、样本外不衰减，但触发样本较少，外推需谨慎。</div>'
    : '<div class="note">全区间未触发。</div>';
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
    '<p>成长/价值两腿周频轮动：T 日收盘产生信号、T+1 执行，严格零前视。主引擎复刻研报买卖点（价格动量闸门+1周确认+MA40趋势过滤）；副引擎V4 牛市满仓+连续动量仓位+成长腿强势集中；组合版V4 在副引擎之上叠加极端过热熔断。</p>'+
    '<h3>九因子投票体系</h3><ul>'+
    '<li><b>价格动量</b>：多周期涨幅相对强弱</li>'+
    '<li><b>成交额动量</b>：两腿成交额趋势对比（baostock 数据）</li>'+
    '<li><b>主力/超大单资金流</b>：东方财富逐月资金流</li>'+
    '<li><b>融资余额</b>：上交所融资情绪倾向</li>'+
    '<li><b>净利润增速</b>：风格相对盈利动能</li>'+
    '<li><b>股息率</b>：价值腿防御属性度量</li>'+
    '<li><b>PPI-CPI 剪刀差</b>：宏观利润环境</li>'+
    '<li><b>固定资产投资</b>：经济周期位置</li>'+
    '<li><b>M1-M2 剪刀差</b>：流动性活化程度</li>'+
    '</ul>'+
    '<h3>风控机制</h3><ul>'+
    '<li><b>牛熊自适应闸门</b>：Kaufman 效率比判别单边/震荡，fit 门控切换引擎</li>'+
    '<li><b>cooldown 回撤断路器</b>：回撤超阈值进入冷却期强制避险</li>'+
    '<li><b>过热熔断</b>：20日涨幅>20% 且高位回撤加速时降至 30% 仓位 40 个交易日</li>'+
    '</ul>'+
    '<p class="note">'+D.meta.calc+'。全区间（2011-01-04 ~ '+D.meta.end+'）三引擎绩效：主引擎累计 '+pct(statsOf(D.nav.main).total)+'，副引擎V4 累计 '+pct(statsOf(D.nav.aggressive).total)+'，组合版V4 累计 '+pct(statsOf(D.nav.blend).total)+'。</p>';
}

async function loadData(){
  const base='data/';
  const opt={cache:'no-store'};
  const [meta,nav,mon,yr,sig,dd,audit,flow]=await Promise.all([
    fetch(base+'meta.json',opt).then(r=>r.json()),
    fetch(base+'nav.json',opt).then(r=>r.json()),
    fetch(base+'monthly.json',opt).then(r=>r.json()),
    fetch(base+'yearly.json',opt).then(r=>r.json()),
    fetch(base+'signal.json',opt).then(r=>r.json()),
    fetch(base+'drawdown.json',opt).then(r=>r.json()),
    fetch(base+'audit.json',opt).then(r=>r.json()).catch(()=>({runs:[]})),
    fetch(base+'flow.json',opt).then(r=>r.json()).catch(()=>({rows:[]}))
  ]);
  D={meta,dates:nav.dates,nav:nav,heat:mon,years:yr,signal:sig,dd:dd.blend.map(x=>x.v),audit,flow};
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
    document.getElementById('hb_sub').innerHTML='九因子投票 × 牛熊自适应闸门 × 过热熔断 '+meta.version+' —— 累计 <b>'+pct(full.total)+
      '</b> · 年化 <b>'+pct(full.ann)+'</b> · 最大回撤 <b>'+pct(full.mdd)+'</b>';
  }catch(e){}
  renderKpis();renderEquity();renderPit();renderHeat();renderYear();renderSignal();renderFlow();renderAudit();renderAbout();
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
document.querySelectorAll("#range button").forEach(b=>b.addEventListener("click",()=>{
  document.querySelectorAll("#range button").forEach(x=>x.classList.remove("on"));
  b.classList.add("on");renderEquity();
}));
document.querySelectorAll(".navlinks a").forEach(a=>a.addEventListener("click",()=>{
  document.querySelectorAll(".navlinks a").forEach(x=>x.classList.remove("on"));a.classList.add("on");
}));
window.addEventListener('resize',()=>{try{eqChart.resize();}catch(e){}try{ddChart.resize();}catch(e){}});
loadData().catch(e=>{
  document.getElementById('syncPills').innerHTML='<span class="pill err">数据加载失败：'+e.message+'</span>';
  document.getElementById('live').className='live bad';
});
