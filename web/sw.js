"use strict";
// The protected Site must authorize every launch. Never cache private content.
self.addEventListener("fetch",event=>{
 const req=event.request,u=new URL(req.url);
 if(req.mode!=="navigate" || req.method!=="GET" || u.origin!==self.location.origin || u.pathname!=="/" || u.search)return;
 event.respondWith(fetch(req,{cache:'no-store'}).catch(()=>new Response(
 '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Счёт · Нет связи</title><body><main><h1>Нет подключения</h1><p>Для безопасного открытия счетов нужна связь. Данные не удалены.</p><p><a href="/">Повторить</a></p></main></body></html>',
 {status:503,headers:{"Content-Type":"text/html; charset=utf-8","Cache-Control":"no-store"}}
 )));
});
// No skipWaiting, claim, automatic reload or cache of private content.
