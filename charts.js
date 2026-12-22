const $ = selector => document.querySelector(selector);
const fmt = n => n.toLocaleString("en-US");
const pct = n => (100*n).toFixed(2);
const example = study.example;

function position(step) {
  const board = $("#board");
  board.replaceChildren();
  for (let i=0; i<64; i++) {
    const square = i ^ 56; // display rank eight first
    const cell = document.createElement("div");
    if ((i + Math.floor(i/8))%2) cell.className="dark";
    if (square === example.squares[step]) cell.className="mark";
    cell.textContent=example.boards[step][square];
    board.append(cell);
  }
  board.setAttribute("aria-label",step?"After 41. Kg1, White king on g1":"Before 41. Kg1, White king on g2");
  $(".casehead b").textContent=step?"After White’s move":"White to move";
  $(".casehead strong").textContent=step?"−442 cp":"0:04";
  $("output").textContent=step?(example.after/100).toFixed(2):"+"+(example.before/100).toFixed(2);
  document.querySelectorAll("button").forEach((b,j)=>b.setAttribute("aria-pressed",j===step));
}
document.querySelectorAll("button").forEach((b,j)=>b.onclick=()=>position(j));
position(0);

const groups=["≤ −401","−400 to −301","−300 to −201","−200 to −126","−125 to −76","−75 to −26","−25 to +25","+26 to +75","+76 to +125","+126 to +200","+201 to +300","+301 to +400","≥ +401"];
function plot() {
  const svg=$("#plot"), width=svg.clientWidth, height=width<450?220:285;
  const x=v=>34+(v+660)*(width-48)/1320, y=v=>height-30-v*(height-48);
  const index=Number($("#gap").value), selected=study.gaps[index];
  const green="#04675e";
  svg.setAttribute("height",height);
  let html="";
  for(const tick of [0,25,50,75,100]) {
    html+='<path d="M34 '+y(tick/100)+' H'+width+'" stroke="#d9e1dd"/><text x="0" y="'+(y(tick/100)+4)+'">'+tick+'</text>';
  }
  for(const tick of [-600,-300,0,300,600]) {
    html+='<text text-anchor="middle" x="'+x(tick)+'" y="'+(height-8)+'">'+tick+'</text>';
  }
  html+='<path d="M'+x(selected.gap)+' 12 V'+y(0)+'" stroke="#849696"/>';
  for (const field of ["elo","white_score"]) {
    const points=study.gaps.map(d=>x(d.gap)+","+y(d[field])).join(" ");
    html+='<polyline points="'+points+'" fill="none" stroke-width="2.5" '+(field==="elo"?'stroke="#ac4626" stroke-dasharray="6 4"':'stroke="'+green+'"')+'/>';
  }
  study.gaps.forEach((d,j)=>html+='<circle cx="'+x(d.gap)+'" cy="'+y(d.white_score)+'" r="'+(index===j?7:4)+'" fill="'+green+'" stroke="white"/>');
  svg.innerHTML='<g font-size="12" fill="#40555e">'+html+'</g>';
  $("#gap").setAttribute("aria-valuetext",groups[index]);
  $("#detail").innerHTML=groups[index]+" points · "+fmt(selected.n)+" games<br>White "+pct(selected.white_score)+" · Elo "+pct(selected.elo)+" per 100";
}
$("#gap").oninput=plot;
window.addEventListener("resize",plot);
plot();

function rates() {
  const tier=$("#tier").value;
  $("#rates").innerHTML=study.clock.filter(d=>(d.tier||"All ratings")===tier).map(d=>
    '<div class="row"><span>'+d.time_band.replaceAll("-","–")+'</span><span class="track" aria-hidden="true"><i style="left:'+d.low*400+'%;width:'+(d.high-d.low)*400+'%"></i><b style="left:'+d.rate*400+'%"></b></span><span>'+pct(d.rate)+'%<em>'+fmt(d.events)+' / '+fmt(d.moves)+'</em><em>'+pct(d.low)+'–'+pct(d.high)+'%</em></span></div>'
  ).join("");
}
$("#tier").onchange=rates;
rates();
