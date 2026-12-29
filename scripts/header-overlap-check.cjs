const assert=require("node:assert/strict");
// Actual application page, synthetic fixture only. DPR influences physical pixel
// count, not CSS breakpoints: include both likely folded-portrait CSS widths.
module.exports=async function headerOverlapCheck(p,nav,guard){
 const originalViewport=p.viewportSize();
 const originalSize=await p.evaluate(()=>document.documentElement.dataset.miniSize||"");
 const originalOpacity=await p.evaluate(()=>document.documentElement.style.getPropertyValue("--panel-opacity"));
 const originalTheme=await p.evaluate(()=>document.documentElement.dataset.miniTheme||"");
 // Deliberately translucent appearance: only sticky chrome should be opaque.
 await p.evaluate(()=>document.documentElement.style.setProperty("--panel-opacity",".55"));
 const sizes=[[320,780],[390,844],[675,705],[742,776],[720,900],[1440,900]];
 try{
  for(const section of ["Главная","Счета"]){
   if(section==="Счета"){await nav(section);await guard(section)}
   for(const [width,height] of sizes)for(const size of ["100","125"]){
    await p.setViewportSize({width,height});
    await p.evaluate(size=>{document.documentElement.dataset.miniSize=size;document.documentElement.style.setProperty("--panel-opacity",".55");window.scrollTo(0,0)},size);
    await p.waitForFunction(()=>!document.querySelector(".skeleton")&&!!document.querySelector("main .mini-header .mini-page-action button"));
    // CSS reflow + ResizeObserver delivery after viewport and text-size change.
    await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    const action=p.getByRole("button",{name:"Новый счёт",exact:true});
    assert.equal(await action.count(),1,"duplicate primary action");
    const geometry=await p.evaluate(()=>{
     const bar=document.querySelector(".mini-mobilebar"),head=document.querySelector("main .mini-header"),action=(bar.offsetHeight&&bar.classList.contains("jr-bar")?bar:head).querySelector(".mini-page-action button"),main=document.querySelector("main");
     const spacer=document.createElement("div");spacer.id="test-header-scroll-space";spacer.setAttribute("aria-hidden","true");spacer.style.height="1200px";spacer.style.pointerEvents="none";main.append(spacer);
     const rect=n=>n.getBoundingClientRect().toJSON();
     return {bar:rect(bar),head:rect(head),title:rect(head.querySelector("h1")),description:rect(head.querySelector("p")||head),action:rect(action)}
    });
    try{
     if(width<=760&&section==="Главная"){
      // The register action now lives inside the sticky bar. It must remain
      // reachable as rows scroll behind it, including with larger text.
      assert.ok(geometry.bar.height>0&&geometry.action.top>=geometry.bar.top&&geometry.action.bottom<=geometry.bar.bottom,JSON.stringify(geometry));
      await p.evaluate(()=>window.scrollTo(0,400));await p.waitForFunction(()=>!document.querySelector(".jr-bar")?.hasAttribute("data-mini-at-top"));await action.focus();
      const sticky=await action.evaluate(b=>{
       const bar=b.closest(".mini-mobilebar"),h=bar.getBoundingClientRect(),r=b.getBoundingClientRect();
       return {top:h.top,height:h.height,focus:document.activeElement===b,hit:b.contains(document.elementFromPoint((r.left+r.right)/2,(r.top+r.bottom)/2)),
        gap:r.left-bar.querySelector(".jr-org").getBoundingClientRect().right,background:getComputedStyle(bar).backgroundColor,
        padding:parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop)}
      });
      assert.ok(Math.abs(sticky.top)<=1&&sticky.focus&&sticky.hit&&sticky.gap>=0&&sticky.padding>=sticky.height+8,JSON.stringify(sticky));
      assert.ok(!/^rgba\(/.test(sticky.background)||/[, ]1\)$/.test(sticky.background),JSON.stringify(sticky));
     }else if(width<=760){
      assert.ok(geometry.bar.height>0,JSON.stringify(geometry));
      assert.ok(geometry.title.top>=geometry.bar.bottom-1&&geometry.description.top>=geometry.bar.bottom-1&&geometry.action.top>=geometry.bar.bottom-1,JSON.stringify(geometry));
      // Scroll until header action physically overlaps the sticky chrome.
      // Its overlap rectangle must be occluded BY chrome, not paint/click above it.
      await p.evaluate(()=>{
       const bar=document.querySelector(".mini-mobilebar").getBoundingClientRect(),button=document.querySelector("main .mini-header .mini-page-action button").getBoundingClientRect();
       window.scrollTo(0,button.top+scrollY-bar.height/2)
      });
      const overlap=await p.evaluate(()=>{
       const bar=document.querySelector(".mini-mobilebar"),button=document.querySelector("main .mini-header .mini-page-action button"),h=bar.getBoundingClientRect(),r=button.getBoundingClientRect();
       const top=Math.max(h.top,r.top),bottom=Math.min(h.bottom,r.bottom),x=(r.left+r.right)/2,y=(top+bottom)/2;
       const hit=document.elementFromPoint(x,y);
       return {top,bottom,bar:h.toJSON(),button:r.toJSON(),hit:hit?.tagName,chromeOwnsHit:bar.contains(hit),actionOwnsHit:button.contains(hit),background:getComputedStyle(bar).backgroundColor,scrollPadding:parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop)}
      });
      assert.ok(overlap.bottom-overlap.top>5,JSON.stringify({width,height,size,section,overlap}));
      assert.ok(overlap.chromeOwnsHit&&!overlap.actionOwnsHit,"Sticky header obscured: "+JSON.stringify({width,height,size,section,overlap}));
      assert.ok(!/^rgba\(/.test(overlap.background)||/[, ]1\)$/.test(overlap.background),"Sticky chrome is transparent: "+JSON.stringify(overlap));
      assert.ok(overlap.scrollPadding>=overlap.bar.height+8,"Scroll offset smaller than real header: "+JSON.stringify(overlap));
      await p.evaluate(()=>{window.scrollTo(0,document.documentElement.scrollHeight);const button=document.querySelector("main .mini-header .mini-page-action button");button.scrollIntoView({block:"start"});button.focus({preventScroll:true})});
      const focus=await p.evaluate(()=>{
       const bar=document.querySelector(".mini-mobilebar").getBoundingClientRect(),button=document.querySelector("main .mini-header .mini-page-action button"),r=button.getBoundingClientRect();
       return {barBottom:bar.bottom,buttonTop:r.top,buttonBottom:r.bottom,focused:document.activeElement===button,hit:button.contains(document.elementFromPoint((r.left+r.right)/2,(r.top+r.bottom)/2))}
      });
      assert.ok(focus.focused&&focus.hit&&focus.buttonTop>=focus.barBottom-1&&focus.buttonBottom<=height+1,JSON.stringify({width,height,size,section,focus}));
     }else{
      assert.equal(geometry.bar.height,0);
      assert.equal(await p.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue("--panel-opacity").trim()),".55");
      await p.waitForFunction(()=>!document.documentElement.style.getPropertyValue("--mini-mobilebar-height"));
      assert.ok(geometry.action.left>=0&&geometry.action.right<=width+1&&geometry.action.top>=0&&geometry.action.bottom<=height,JSON.stringify(geometry));
     }
     await action.click({trial:true});
    }finally{await p.evaluate(()=>{document.querySelector("#test-header-scroll-space")?.remove();window.scrollTo(0,0)})}
   }
   await actionLaunch(p,guard,section);
  }
  // Existing hidden desktop shell may detach without a ResizeObserver event.
  await p.setViewportSize({width:1440,height:900});
  await p.waitForFunction(()=>document.querySelector(".mini-mobilebar").getBoundingClientRect().height===0);
  await p.evaluate(()=>app.replaceChildren());
  await p.waitForFunction(()=>mobilebarObserver===null&&mobilebarDetachObserver===null&&observedMobilebar===null&&!document.documentElement.style.getPropertyValue("--mini-mobilebar-height"));
  await p.evaluate(()=>run(load));await guard("Счета");
  // Existing pagehide lifecycle also cleans a hidden shell synchronously.
  await p.evaluate(()=>window.dispatchEvent(new Event("pagehide")));
  assert.ok(await p.evaluate(()=>mobilebarObserver===null&&mobilebarDetachObserver===null&&observedMobilebar===null));
  await p.evaluate(()=>run(load));await guard("Счета");
 }finally{
  await p.setViewportSize(originalViewport);
  await p.evaluate(({size,opacity,theme})=>{if(size)document.documentElement.dataset.miniSize=size;else delete document.documentElement.dataset.miniSize;if(theme)document.documentElement.dataset.miniTheme=theme;else delete document.documentElement.dataset.miniTheme;if(opacity)document.documentElement.style.setProperty("--panel-opacity",opacity);else document.documentElement.style.removeProperty("--panel-opacity");window.scrollTo(0,0)},{size:originalSize,opacity:originalOpacity,theme:originalTheme});
 }
 await nav("Главная");await guard("Главная");
 console.log("HEADER_OVERLAP_BROWSER_OK")
};
async function actionLaunch(p,guard,section){
 await p.setViewportSize({width:675,height:705});
 await p.evaluate(()=>{document.documentElement.dataset.miniTheme="dark";window.scrollTo(0,0)});
 // The journal and invoice header intentionally use the selected surface at
 // the top, then become solid when content can travel behind sticky chrome.
 // Ordinary section headers retain their original solid background.
 await assertDarkChrome(p,section==="Главная");
 await p.getByRole("button",{name:"Открыть меню",exact:true}).click();
 const drawer=p.getByRole("dialog",{name:"Меню"});await drawer.waitFor();
 const modalHit=await drawer.evaluate(d=>{const r=d.getBoundingClientRect();return d.contains(document.elementFromPoint((r.left+r.right)/2,(r.top+r.bottom)/2))});
 assert.ok(modalHit,"Drawer must remain above sticky chrome");
 await p.keyboard.press("Escape");await drawer.waitFor({state:"detached"});
 await p.getByRole("button",{name:"Новый счёт",exact:true}).click();await guard("Новый счёт");
 await assertDarkChrome(p,true);
 const dock=await p.locator(".invoice-dock").evaluate(d=>{
  const button=d.querySelector("button");button.scrollIntoView({block:"center"});
  const r=button.getBoundingClientRect(),h=document.querySelector(".mini-mobilebar").getBoundingClientRect();
  return {hit:button.contains(document.elementFromPoint((r.left+r.right)/2,(r.top+r.bottom)/2)),barBottom:h.bottom,buttonTop:r.top}
 });
 assert.ok(dock.hit&&dock.buttonTop>=dock.barBottom,"Dock action hidden or overlapped: "+JSON.stringify(dock));
 await p.getByRole("button",{name:"Назад",exact:true}).click();await guard(section);
}

async function assertDarkChrome(p,translucentAtTop){
 await p.evaluate(()=>{
  const spacer=document.createElement("div");spacer.id="test-header-scroll-space";
  spacer.setAttribute("aria-hidden","true");spacer.style.height="1200px";
  spacer.style.pointerEvents="none";document.querySelector("main").append(spacer);
  window.scrollTo(0,0);
 });
 const inspect=()=>p.evaluate(()=>{
  const bar=document.querySelector(".mini-mobilebar"),s=getComputedStyle(bar),r=bar.getBoundingClientRect();
  const values=s.backgroundColor.match(/[\d.]+/g).map(Number);
  return {alpha:values.length===4?values[3]:1,configured:Number(s.getPropertyValue("--panel-opacity")),
   opacity:Number(s.opacity),top:r.top,height:r.height,scrollY:window.scrollY,background:s.backgroundColor};
 });
 try{
  await p.waitForFunction(()=>window.scrollY===0&&document.querySelector(".mini-mobilebar").hasAttribute("data-mini-at-top"));
  const atTop=await inspect();
  assert.ok(atTop.height>0&&atTop.opacity===1,JSON.stringify(atTop));
  assert.ok(Math.abs(atTop.alpha-(translucentAtTop?atTop.configured:1))<.01,"Unexpected dark top chrome opacity: "+JSON.stringify(atTop));
  if(translucentAtTop)assert.ok(atTop.alpha<1,"Fixture must exercise an actually translucent surface");
  await p.evaluate(()=>window.scrollTo(0,400));
  await p.waitForFunction(()=>window.scrollY>=100&&!document.querySelector(".mini-mobilebar").hasAttribute("data-mini-at-top"));
  const scrolled=await inspect();
  assert.ok(scrolled.scrollY>=100&&Math.abs(scrolled.top)<=1&&scrolled.height>0&&scrolled.opacity===1&&scrolled.alpha===1,"Dark sticky chrome is transparent or not sticky: "+JSON.stringify(scrolled));
 }finally{
  await p.evaluate(()=>{document.querySelector("#test-header-scroll-space")?.remove();window.scrollTo(0,0)});
  await p.waitForFunction(()=>window.scrollY===0&&document.querySelector(".mini-mobilebar").hasAttribute("data-mini-at-top"));
 }
}
