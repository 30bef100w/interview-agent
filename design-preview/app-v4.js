const icons={mic:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="8" y="3" width="8" height="12" rx="4"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3M9 21h6" stroke-linecap="round"/></svg>',file:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M6 3h9l3 3v15H6zM14 3v4h4M9 12h6M9 16h6" stroke-linecap="round"/></svg>',sliders:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 7h16M4 17h16M9 4v6M15 14v6" stroke-linecap="round"/><circle cx="9" cy="7" r="2" fill="currentColor" stroke="none"/><circle cx="15" cy="17" r="2" fill="currentColor" stroke="none"/></svg>',report:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M5 3h10l4 4v14H5zM14 3v5h5M8 13h8M8 17h5" stroke-linecap="round"/></svg>',shield:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M12 3 20 6v5c0 5-3.5 8-8 10-4.5-2-8-5-8-10V6z"/><path d="m9 12 2 2 4-4" stroke-linecap="round" stroke-linejoin="round"/></svg>',search:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 5 5" stroke-linecap="round"/></svg>',sun:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" stroke-linecap="round"/></svg>',history:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 12a8 8 0 1 0 2.4-5.7M4 5v5h5M12 7v5l3 2" stroke-linecap="round" stroke-linejoin="round"/></svg>',target:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><path d="M12 4V2M12 22v-2M4 12H2M22 12h-2" stroke-linecap="round"/></svg>',chart:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 19V5M4 19h16M7 15l3-4 3 2 5-6" stroke-linecap="round" stroke-linejoin="round"/></svg>',upload:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M12 15V4M8 8l4-4 4 4M5 14v5h14v-5" stroke-linecap="round" stroke-linejoin="round"/></svg>',spark:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="m12 3 1.5 5.5L19 10l-5.5 1.5L12 17l-1.5-5.5L5 10l5.5-1.5zM19 16l.6 2.4L22 19l-2.4.6L19 22l-.6-2.4L16 19l2.4-.6z" stroke-linecap="round" stroke-linejoin="round"/></svg>'};
icons.contact = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
icons.link = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="m10 13 4-4M8 16l-1 1a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0m2 1 1-1a4 4 0 0 1 6 6l-4 4a4 4 0 0 1-6 0" transform="translate(1 0)" stroke-linecap="round" stroke-linejoin="round"/></svg>';
// All data and interactions in this directory are local design examples.
function paintIcons(root = document) {
  root.querySelectorAll('[data-icon]').forEach(node => { node.innerHTML = icons[node.dataset.icon] || ''; });
}
paintIcons();

const actionDialog = document.createElement('dialog');
actionDialog.id = 'actionDialog';
actionDialog.className = 'floating-dialog';
actionDialog.setAttribute('aria-labelledby', 'actionDialogTitle');
actionDialog.innerHTML = `<section class="dialog-layout"><header class="dialog-header"><div><p class="dialog-kicker">深问 · 交互预览</p><h2 id="actionDialogTitle"></h2><p id="actionDialogIntro"></p></div><button class="dialog-close" type="button" data-dialog-close aria-label="关闭弹窗">×</button></header><div class="dialog-body" id="actionDialogBody"></div><footer class="dialog-footer"><span class="dialog-preview-note">示例内容，不影响真实账号</span><div id="actionDialogActions"></div></footer></section>`;
document.body.append(actionDialog);

function present(dialog) {
  document.querySelectorAll('dialog[open]').forEach(other => { if (other !== dialog) other.close('cancel'); });
  if (!dialog.open) dialog.showModal();
  document.body.classList.add('modal-open');
}
function openPanel({title, intro, body, next, confirm}) {
  document.getElementById('actionDialogTitle').textContent = title;
  document.getElementById('actionDialogIntro').textContent = intro;
  // Templates here are authored UI. User-entered content is set with textContent.
  document.getElementById('actionDialogBody').innerHTML = body;
  const actions = document.getElementById('actionDialogActions');
  actions.replaceChildren();
  const close = document.createElement('button');
  close.className = 'secondary'; close.type = 'button';
  close.textContent = next || confirm ? '取消' : '关闭';
  close.addEventListener('click', () => actionDialog.close('cancel'));
  actions.append(close);
  if (next) {
    const link = document.createElement('a');
    link.className = 'primary dialog-next'; link.href = next.url; link.textContent = next.label;
    actions.append(link);
  }
  if (confirm) {
    const button = document.createElement('button');
    button.className = 'primary'; button.type = 'button'; button.textContent = confirm.label;
    button.addEventListener('click', () => { confirm.run?.(); actionDialog.close('save'); });
    actions.append(button);
  }
  paintIcons(actionDialog);
  present(actionDialog);
}
function bindDialog(dialog) {
  dialog.addEventListener('click', event => {
    if (event.target.closest('[data-dialog-close]')) dialog.close('cancel');
  });
  let startedOutside = false;
  const isOutside = event => {
    const box = dialog.getBoundingClientRect();
    return event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom;
  };
  dialog.addEventListener('pointerdown', event => { startedOutside = event.target === dialog && isOutside(event); });
  dialog.addEventListener('pointerup', event => {
    if (startedOutside && event.target === dialog && isOutside(event)) dialog.close('cancel');
    startedOutside = false;
  });
  dialog.addEventListener('close', () => {
    if (!document.querySelector('dialog[open]')) document.body.classList.remove('modal-open');
  });
}
bindDialog(actionDialog);

// Match the existing contact feedback dialog; this standalone preview sends nothing.
const contactDialog = document.createElement('dialog');
contactDialog.id = 'contactDialog';
contactDialog.className = 'floating-dialog contact-dialog';
contactDialog.setAttribute('aria-labelledby', 'contactDialogTitle');
contactDialog.setAttribute('aria-describedby', 'contactDialogIntro');
contactDialog.innerHTML = `<form id="contactForm" class="dialog-layout"><header class="dialog-header"><div><p class="dialog-kicker">CONTACT</p><h2 id="contactDialogTitle">意见反馈</h2><p id="contactDialogIntro">内测阶段欢迎直接留言，也可以通过下方方式找到我。</p></div><button class="dialog-close" type="button" data-dialog-close aria-label="关闭意见反馈">×</button></header><div class="dialog-body"><section class="contact-info"><b>联系方式</b><p>邮箱：<a href="mailto:17826489249@163.com">17826489249@163.com</a></p><p>GitHub：<a href="https://github.com/30bef100w/interview-agent" target="_blank" rel="noopener noreferrer">30bef100w/interview-agent</a></p></section><label class="modal-field">反馈类型<select id="feedbackCategory" name="category"><option value="bug">Bug</option><option value="ux" selected>体验建议</option><option value="feature">功能想要</option><option value="other">其他</option></select></label><label class="modal-field">意见内容（必填）<textarea id="feedbackContent" name="content" class="modal-textarea" rows="5" required minlength="2" maxlength="4000" placeholder="描述你遇到的问题或建议，越具体越好…"></textarea></label><label class="modal-field">你的联系方式（选填）<input id="feedbackContact" name="contact" maxlength="256" placeholder="微信 / 邮箱，方便回访" /></label><p class="modal-caption" id="feedbackPreviewStatus" role="status" aria-live="polite">设计预览：提交仅演示本地交互，不会发送反馈。</p></div><footer class="dialog-footer"><div><button class="secondary" type="button" data-dialog-close>取消</button><button class="primary" type="submit">提交反馈（预览）</button></div></footer></form>`;
document.body.append(contactDialog);
bindDialog(contactDialog);
const contactForm = document.getElementById('contactForm');
const feedbackContent = document.getElementById('feedbackContent');
feedbackContent.addEventListener('input', () => feedbackContent.setCustomValidity(''));
contactForm.addEventListener('submit', event => {
  event.preventDefault();
  if (feedbackContent.value.trim().length < 2) {
    feedbackContent.setCustomValidity('请填写具体的问题或建议。');
    feedbackContent.reportValidity();
    return;
  }
  document.getElementById('feedbackPreviewStatus').textContent = '已完成本地提交演示，反馈未发送。正式反馈请使用线上平台的意见反馈入口。';
});
function openContact() {
  contactForm.reset();
  feedbackContent.setCustomValidity('');
  document.getElementById('feedbackPreviewStatus').textContent = '设计预览：提交仅演示本地交互，不会发送反馈。';
  present(contactDialog);
}


const panels = {
  upload: {title:'添加简历', intro:'选择其他版本用于练习。', body:'<label class="modal-upload">选择本地简历<input type="file" accept=".pdf,.docx" /><small>预览仅选择文件，不上传或解析。</small></label>', confirm:{label:'完成预览'}},
  "resume-peek": {title:'我的简历', intro:'选择用于本场练习的简历，或添加其他版本。', body:`<label class="modal-choice"><input type="radio" name="modalResume" checked /><span><b>后端开发_简历.pdf</b><small>示例简历 · 已解析</small></span><span class="modal-tag">当前使用</span></label><label class="modal-upload">选择本地简历<input id="previewResumeFile" type="file" accept=".pdf,.docx" /><small>此预览仅在本机显示文件名，不上传或解析文件。</small></label>`, confirm:{label:'使用这份简历'}},
  feishu: {title:'飞书面试绑定', intro:'管理飞书与当前账号的连接。', body:`<div class="modal-info"><b>已绑定 · 示例状态</b><p>可在飞书中练习，面试记录同步到深问账号。此预览不会变更真实绑定。</p></div>`},
  account: {title:'账号信息', intro:'个人训练空间', body:`<div class="modal-account"><span class="avatar">X</span><div><b>xuyongqi</b><small>个人账号 · 示例资料</small></div></div>`},
  voice: {title:'语音回答', intro:'整理好思路后，再开始表达。', body:`<div class="modal-info"><b>语音输入预览</b><p>当前仅展示弹窗，不开启麦克风。你可以关闭后继续文字作答。</p></div>`},
  search: {title:'搜索功能', intro:'选择你想打开的功能。', body:`<div class="modal-menu"><a href="./resume-v4.html">我的简历 →</a><a href="./history-v4.html">面试记录 →</a><a href="./settings-v4.html">模型设置 →</a></div>`}
};

// Dialogs are only for local selections and confirmations, never primary destinations.
const setup = document.getElementById('interviewSetup');
const customDialog = document.getElementById('customDialog');
let openCustom = null;
let savedJD = '';
if (setup && customDialog) {
  bindDialog(customDialog);
  const fields = {
    count: document.getElementById('questionCount'), focus: document.getElementById('practiceFocus'),
    dedup: document.getElementById('dedupScope'), skip: document.getElementById('skipCoding'),
    review: document.getElementById('reviewMode')
  };
  const defaults = {count:8,focus:'',dedup:'all',skip:false,review:false};
  let saved = {...defaults};
  const specialized = () => setup.querySelector('[name="mode"]:checked').value === 'specialized';
  const readDraft = () => ({count:Number(fields.count.value),focus:fields.focus.value.trim(),dedup:fields.dedup.value,skip:fields.skip.checked,review:fields.review.checked});
  function syncDraft() {
    document.getElementById('roundCountValue').textContent = fields.count.value + ' 轮';
    fields.skip.disabled = specialized();
    document.getElementById('skipCodingHint').textContent = specialized() ? '仅全流程混合面可用' : '全流程中只练项目、技术基础和 HR';
  }
  function writeDraft(value) {
    fields.count.value=value.count; fields.focus.value=value.focus; fields.dedup.value=value.dedup;
    fields.skip.checked=value.skip; fields.review.checked=value.review;
    syncDraft();
  }
  function renderSummary() {
    const isSpecialized = specialized();
    document.getElementById('specializedTypes').hidden = !isSpecialized;
    document.getElementById('summaryMode').textContent = isSpecialized ? '专项 · '+setup.querySelector('[name="type"]:checked').value : '全流程混合面';
    document.getElementById('summaryRole').textContent = document.getElementById('targetRole').value;
    document.getElementById('summaryCount').textContent = saved.count + ' 轮';
    const changes=[];
    if(saved.count!==8) changes.push('总轮次：'+saved.count+' 轮');
    if(saved.focus) changes.push('训练重点：'+saved.focus);
    if(saved.dedup!=='all') changes.push('题目去重：'+({last10:'近 10 场不重复',last5:'近 5 场不重复',none:'允许重复'}[saved.dedup]));
    if(saved.skip&&!isSpecialized) changes.push('去掉算法环节');
    if(saved.review) changes.push('复习模式');
    const status=document.getElementById('customState');
    status.textContent=changes.length?'已调整 '+changes.length+' 项':'使用默认';
    status.classList.toggle('has-changes',changes.length>0);
    const summary=document.getElementById('customSummary');
    summary.replaceChildren(...changes.map(text=>{const li=document.createElement('li');li.textContent=text;return li;}));
    summary.hidden=changes.length===0;
    syncDraft();
  }
  openCustom = () => { writeDraft(saved); present(customDialog); };
  document.getElementById('resetCustom').addEventListener('click',()=>writeDraft(defaults));
  const save = () => { saved=readDraft(); renderSummary(); customDialog.close('save'); };
  document.getElementById('saveCustom').addEventListener('click',save);
  document.getElementById('customForm').addEventListener('submit',event=>{event.preventDefault();save();});
  customDialog.addEventListener('input',syncDraft);
  customDialog.addEventListener('close',()=>writeDraft(saved));
  setup.addEventListener('change',renderSummary);
  setup.addEventListener('submit',event=>event.preventDefault());
  renderSummary();
}

document.addEventListener('click',event=>{
  const trigger=event.target.closest('[data-action]');
  if(!trigger)return;
  event.preventDefault();
  const action=trigger.dataset.action;
  if(action==='contact'){openContact();return;}
  if(action==='custom'&&openCustom){openCustom();return;}
  if(action==='launch'){
    openPanel({title:'准备开始面试',intro:'确认本场练习设置。',body:'<div class="modal-info"><b id="launchMode"></b><p id="launchSummary"></p></div>',next:{url:'./interview-v4.html',label:'进入面试'}});
    document.getElementById('launchMode').textContent=document.getElementById('summaryMode').textContent;
    document.getElementById('launchSummary').textContent=document.getElementById('summaryRole').textContent+' · '+document.getElementById('summaryCount').textContent;
    return;
  }
  if(action==='jd'){
    openPanel({title:'岗位描述',intro:'添加目标岗位的要求，让提问更贴近求职方向。',body:'<label class="modal-field">目标岗位 JD<textarea id="previewJD" class="modal-textarea" maxlength="4000" rows="7" placeholder="粘贴岗位职责与任职要求（选填）"></textarea></label>',confirm:{label:'完成',run:()=>{
      savedJD=document.getElementById('previewJD').value.trim();
      const preview=document.getElementById('jdPreview');
      if(preview){preview.textContent=savedJD.length>120?savedJD.slice(0,120)+'…':savedJD;preview.hidden=!savedJD;}
    }}});
    document.getElementById('previewJD').value=savedJD;return;
  }
  if(action==='quit'){
    openPanel({title:'退出本场面试？',intro:'确认后返回工作台。',body:'<div class="modal-info"><p>当前是界面预览，不会更改真实面试进度。</p></div>',next:{url:'./index-v4.html',label:'退出并返回'}});return;
  }
  if(action==='send'){
    const answer=document.querySelector('.answer-placeholder');
    if(!answer?.value.trim()){openPanel({title:'先写下你的回答',intro:'准备好后再提交。',body:'<div class="modal-info"><p>关闭弹窗即可继续作答。</p></div>'});return;}
    openPanel({title:'提交这段回答？',intro:'先确认内容；关闭后可以继续修改。',body:'<div class="answer-review" id="answerReview"></div><p class="modal-caption">仅预览，不发送给模型或服务器。</p>',confirm:{label:'确认（预览）'}});
    document.getElementById('answerReview').textContent=answer.value;return;
  }
  if(panels[action])openPanel(panels[action]);
});

document.addEventListener('keydown',event=>{
  if((event.metaKey||event.ctrlKey)&&event.key.toLowerCase()==='k'){
    event.preventDefault();openPanel(panels.search);
  }
});
