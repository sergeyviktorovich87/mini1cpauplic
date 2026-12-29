// Numeric contrast against worst existing tinted background (55–75%), row accents included.
const assert=require('node:assert/strict'),fs=require('node:fs');
const css=fs.readFileSync('web/server-ui.css','utf8'),journal=fs.readFileSync('web/journal.css','utf8');
for(const v of [55,60,65,70,75,80,85,90,95,97,100]){const m=css.match(new RegExp(`\\[data-mini-opacity="${v}"\\]\\{--panel-opacity:([.0-9]+)\\}`));assert.ok(m);assert.equal(Number(m[1]),v/100)}
const colors=s=>s.match(/[a-f0-9]{2}/gi).map(x=>parseInt(x,16)),lum=a=>a.map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0),contrast=(a,b)=>{const x=lum(a),y=lum(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
const rules=journal.split('/* Optional 55–75% glass:')[1];assert.ok(rules);
for(const [theme,marker,panels,back,ink] of [['light',':not([data-mini-theme="dark"])',[[255,255,255]],[143,146,151],['#232540']],['dark','[data-mini-theme="dark"]{',[[23,35,60],[34,36,55]],[133,138,150],['#f2effe','#f4f7ff']]]){
 const rule=rules.split('\n').find(l=>l.includes(marker)&&l.includes('--glass-link:'));assert.ok(rule);
 const color=k=>colors(rule.match(new RegExp(`--${k}:(#[0-9a-f]{6})`))[1]);
 const foreground=['glass-muted','glass-sub','glass-link','red','green','amber'].map(color).concat(ink.map(colors));
 let worst=Infinity;for(const panel of panels)for(const opacity of [.55,.60,.65,.70,.75])for(const accent of ['#7057da','#2366d1','#3263c5','#16756b','#92601a','#596888','#5f4bc9','#245ac9','#126e66','#956414','#53617a'].map(colors))for(const tint of [0,.05,.08]){
  const blended=panel.map((v,i)=>v*opacity+back[i]*(1-opacity)).map((v,i)=>v*(1-tint)+accent[i]*tint);
  for(const f of foreground)worst=Math.min(worst,contrast(f,blended));
 }assert.ok(worst>=4.5,theme+' minimum '+worst);console.log('LOW_OPACITY_CONTRAST_OK',theme,worst.toFixed(3));
}
