// סנכרון "הקניות שלי" – להדביק ב-Apps Script של גיליון גוגל ולפרוס כאפליקציית אינטרנט
const SH='data';
function sheet_(){const ss=SpreadsheetApp.getActive();return ss.getSheetByName(SH)||ss.insertSheet(SH)}
function out_(o){return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON)}
function auth_(k){const p=PropertiesService.getScriptProperties();let s=p.getProperty('KEY');
  if(!s&&k&&String(k).length>=16){p.setProperty('KEY',String(k));s=String(k)}return !!s&&k===s}
function doGet(e){const k=e.parameter.k;if(!auth_(k))return out_({err:'key'});
  const since=+e.parameter.since||0,sh=sheet_(),now=Date.now(),rows=[];
  if(sh.getLastRow()){sh.getDataRange().getValues().forEach(r=>{if(!r[0]||+r[1]<=since)return;
    rows.push({id:String(r[0]),ts:+r[1],del:!!r[2],json:r.slice(3).map(c=>String(c).slice(1)).join('')})})}
  return out_({ok:1,now:now,rows:rows})}
function doPost(e){const b=JSON.parse(e.postData.contents);if(!auth_(b.k))return out_({err:'key'});
  const lock=LockService.getScriptLock();lock.waitLock(25000);
  try{const sh=sheet_(),n=sh.getLastRow(),idx={};
    if(n)sh.getRange(1,1,n,1).getValues().forEach((r,i)=>{idx[r[0]]=i+1});
    let ts=Date.now();
    (b.puts||[]).forEach(p=>{const j=p.del?'':String(p.json||''),parts=[];for(let i=0;i<j.length;i+=40000)parts.push('~'+j.slice(i,i+40000));
      const row=[String(p.id),ts,p.del?1:''].concat(parts);let r=idx[p.id];if(!r){r=sh.getLastRow()+1;idx[p.id]=r}
      const w=Math.max(sh.getLastColumn(),row.length);sh.getRange(r,1,1,w).clearContent();
      const rg=sh.getRange(r,1,1,row.length);rg.setNumberFormat('@');rg.setValues([row]);ts++});
    return out_({ok:1,now:ts})}finally{lock.releaseLock()}}
