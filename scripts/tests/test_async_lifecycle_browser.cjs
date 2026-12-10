// Private QA actors on DEV/test only. No business record is saved by this test.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium}=require(process.env.TP_PLAYWRIGHT_MODULE||'../../frontend/node_modules/playwright');
const base=process.env.TP_LIFECYCLE_BASE||'http://localhost:18079';
assert(/^http:\/\/(localhost|127\.0\.0\.1):(18079|18089)$/.test(base),'Use the isolated test server or DEV SSH tunnel');
const login=JSON.parse(fs.readFileSync(process.env.TP_LIFECYCLE_LOGIN_FILE,'utf8'));
assert(['tp_tanphat_test','tp_tanphat_review'].includes(login.db));
const out=path.resolve(process.env.TP_LIFECYCLE_OUTPUT||'.local/async-lifecycle/regression');fs.mkdirSync(out,{recursive:true});
const actions=[
 ['Home','tp_web_home.action_home'],['HR','tp_hr_workspace.action_overview'],
 ['Organization','tp_hr_workspace.action_org_chart'],['Employees','tp_hr_workspace.action_employees'],
 ['Attendance','tp_hr_attendance.action_dashboard'],['Attendance board','tp_hr_attendance.action_board'],
 ['My attendance','tp_hr_attendance.action_mine'],['Requests','tp_request.action_overview'],
 ['My requests','tp_request.action_mine'],['Announcements','tp_digital_office.action_announcements'],
 ['Tasks','tp_personal_tools.action_personal_todo'],['Equipment','tp_equipment.action_equipment'],
];
async function action(page,id){
 console.log('OPEN',id);
 await page.evaluate(id=>odoo.__WOWL_DEBUG__.root.env.services.action.doAction(id),id);
 console.log('READY',id);
}
async function main(){
 const browser=await chromium.launch({headless:true,channel:process.env.TP_BROWSER_CHANNEL||'msedge'});
 const results=[],errors=[],expectedNetworkErrors=[];
 try{
  // Distinct browser contexts, cookies and credentials for each role.
  for(const [index,account] of login.accounts.entries()){
   const context=await browser.newContext({viewport:{width:1440,height:1000},locale:'vi-VN'});
   await context.tracing.start({screenshots:true,snapshots:true,sources:true});
   const page=await context.newPage();page.setDefaultTimeout(45000);
   const ownErrors=[];let offlineUntil=0,meetingWrites=0;
   page.on('pageerror',e=>ownErrors.push({type:'pageerror',message:e.message}));
   page.on('request',r=>{if(/\/tp_save_calendar_event|\/tp_room_book(?:#|$)|\/tp_room_cancel_booking/.test(r.url()))meetingWrites++;});
   page.on('console',e=>{if(e.type()==='error'){
    const item={type:'console',message:e.text()};
    if(Date.now()<offlineUntil&&item.message==='Failed to load resource: net::ERR_INTERNET_DISCONNECTED')expectedNetworkErrors.push({role:index,...item});
    else ownErrors.push(item);
   }});
   await page.addInitScript(()=>{window.__lifecycleRejections=[];window.addEventListener('unhandledrejection',e=>window.__lifecycleRejections.push(String(e.reason?.stack||e.reason)));});
   try{
    await page.goto(base+'/web/login?db='+login.db,{waitUntil:'domcontentloaded'});
    await page.locator('[name=login]').fill(account.login);await page.locator('[name=password]').fill(account.password);
    await Promise.all([page.waitForURL(u=>!/login|dang-nhap/.test(u.pathname)),page.locator('button[type=submit]').click()]);
    await page.waitForFunction(()=>!!window.odoo?.__WOWL_DEBUG__?.root?.env?.services?.action);
    await page.evaluate(()=>{
     const bus=odoo.__WOWL_DEBUG__.root.env.services.bus_service,nb=bus.notificationBus;
     window.__lifecycleListeners=new Map();
     const add=nb.addEventListener.bind(nb),remove=nb.removeEventListener.bind(nb);
     nb.addEventListener=(t,f,...args)=>{if(t.startsWith('tp_personal_tools/')){const s=window.__lifecycleListeners.get(t)||new Set();s.add(f);window.__lifecycleListeners.set(t,s);}return add(t,f,...args);};
     nb.removeEventListener=(t,f,...args)=>{window.__lifecycleListeners.get(t)?.delete(f);return remove(t,f,...args);};
    });
    let delayed=true;
    await page.route('**/web/dataset/call_kw/**',async route=>{
     if(delayed&&/search_read|web_search_read|tp_get_calendar|tp_room_board|tp_meeting_participant/.test(route.request().url())){
      const response=await route.fetch();await new Promise(r=>setTimeout(r,350));
      await route.fulfill({response});
     }else await route.continue();
    });
    for(let n=0;n<20;n++){
     await action(page,n%2?'calendar.action_calendar_event':'tp_personal_tools.action_room_booking_board');
     await page.locator(n%2?'.o_tp_personal_calendar':'.tp-rb').waitFor();
     await page.evaluate(()=>{const b=odoo.__WOWL_DEBUG__.root.env.services.bus_service;for(const t of ['tp_personal_tools/calendar_updated','tp_personal_tools/room_booking_updated'])b.notificationBus.trigger(t,{id:Date.now(),payload:{dates:[]}});});
    }
    await action(page,'tp_web_home.action_home');
    await page.waitForTimeout(600); // Allow the explicit 250 ms reload timers to fire if leaked.
    const listeners=await page.evaluate(()=>[...window.__lifecycleListeners.values()].reduce((n,s)=>n+s.size,0));
    assert.equal(listeners,0,'navigation must remove both personal-tools bus callbacks');
    results.push({role:index,scenario:'20 delayed navigations with bus',listeners});
    await action(page,'calendar.action_calendar_event');
    for(const mode of ['Ngày','Tháng','Danh sách','Tuần']){
     await page.locator('.tp-cal-mode-switcher').getByRole('tab',{name:mode,exact:true}).click();
     await action(page,'tp_personal_tools.action_room_booking_board');
     await action(page,'calendar.action_calendar_event');
    }
    await page.locator('.tp-cal-search-input').fill('kiểm tra');
    await action(page,'tp_personal_tools.action_room_booking_board');
    await action(page,'calendar.action_calendar_event');
    await page.locator('.tp-cal-create-btn').click();
    await page.locator('.tp-cal-dialog-body').waitFor();
    const colleague=page.locator('.tp-cal-dialog-body .tp-pt-colleague-picker input').first();
    if(await colleague.count()){await colleague.fill('qa');}
    await page.locator('.modal-footer').getByRole('button',{name:'Hủy',exact:true}).click();
    await page.locator('.tp-cal-dialog-body').waitFor({state:'hidden'});
    await action(page,'tp_personal_tools.action_room_booking_board');
    await page.getByRole('button',{name:'Đặt phòng',exact:true}).click();
    await page.locator('.tp-rb-overlay.is-form').waitFor();
    const picker=page.locator('.tp-mpp');
    for(const name of ['Cá nhân','Toàn thể công ty','Phòng ban']){
     await picker.getByRole('tab',{name,exact:true}).click();
    }
    await page.locator('.tp-rb-overlay.is-form').getByRole('button',{name:'Hủy bỏ',exact:true}).click();
    await page.locator('.tp-rb-overlay.is-form').waitFor({state:'hidden'});
    // Read-only reconnect and visibility stimuli never replay writes.
    offlineUntil=Date.now()+2500;
    await context.setOffline(true);await page.evaluate(()=>window.dispatchEvent(new Event('offline')));
    await context.setOffline(false);await page.evaluate(()=>{
     window.dispatchEvent(new Event('online'));window.dispatchEvent(new Event('pageshow'));window.dispatchEvent(new Event('focus'));
     document.dispatchEvent(new Event('visibilitychange'));
     const b=odoo.__WOWL_DEBUG__.root.env.services.bus_service;b.bus.trigger('BUS:RECONNECT');
    });
    delayed=false;
    for(const width of [360,390,768,1440]){
     await page.setViewportSize({width,height:900});
     for(const [label,id] of [['calendar','calendar.action_calendar_event'],['room','tp_personal_tools.action_room_booking_board']]){
      await action(page,id);await page.locator(label==='calendar'?'.o_tp_personal_calendar':'.tp-rb').waitFor();
      await page.screenshot({path:path.join(out,`${index}-${width}-${label}.png`)});
     }
    }
    await page.setViewportSize({width:1440,height:1000});
    for(const [label,id] of actions){
     // HR-management-only actions are deliberately tested by the system QA role.
     if(index&&['HR','Employees','Attendance','Attendance board','Equipment'].includes(label))continue;
     await action(page,id);await page.screenshot({path:path.join(out,`${index}-${label.replace(/ /g,'-')}.png`)});
     results.push({role:index,module:label,url:page.url()});
    }
    await action(page,'calendar.action_calendar_event');
    const calendarUrl=page.url();await action(page,'tp_personal_tools.action_room_booking_board');
    await page.goBack({waitUntil:'domcontentloaded'});await page.locator('.o_tp_personal_calendar').waitFor();
    await page.goForward({waitUntil:'domcontentloaded'});await page.locator('.tp-rb').waitFor();
    await page.goto(calendarUrl,{waitUntil:'domcontentloaded'});await page.locator('.o_tp_personal_calendar').waitFor();
    await page.reload({waitUntil:'domcontentloaded'});await page.locator('.o_tp_personal_calendar').waitFor();
    assert.equal(meetingWrites,0,'reconnect and form cancellation must not submit a meeting');
    const rejections=await page.evaluate(()=>window.__lifecycleRejections);
    errors.push(...ownErrors.map(e=>({role:index,...e})),...rejections.map(message=>({role:index,type:'unhandledrejection',message})));
   }catch(e){
    errors.push({role:index,type:'scenario',message:e.message},...ownErrors.map(item=>({role:index,...item})));
    await page.screenshot({path:path.join(out,`role-${index}-failure.png`)}).catch(()=>{});
    throw e;
   }finally{
    await context.tracing.stop({path:path.join(out,`role-${index}-trace.zip`)});await context.close();
    fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({results,errors,expectedNetworkErrors},null,2));
   }
  }
  assert.equal(errors.length,0,JSON.stringify(errors.slice(0,3)));
  console.log('ASYNC_BROWSER_REGRESSION_OK',JSON.stringify({cases:results.length,errors:errors.length,expectedNetworkErrors:expectedNetworkErrors.length,accounts:login.accounts.length}));
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
