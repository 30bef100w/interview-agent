// Local design interactions only. No data leaves the browser.
document.querySelectorAll('[data-record-filter]').forEach(button=>button.addEventListener('click',()=>{
  document.querySelectorAll('[data-record-filter]').forEach(tab=>{tab.classList.toggle('selected',tab===button);tab.setAttribute('aria-pressed',String(tab===button));});
  document.querySelectorAll('[data-record-status]').forEach(row=>{row.hidden=button.dataset.recordFilter!=='all'&&row.dataset.recordStatus!==button.dataset.recordFilter;});
}));
document.querySelectorAll('[data-review-select]').forEach(button=>button.addEventListener('click',()=>{
  document.querySelectorAll('[data-review-select]').forEach(tab=>{tab.classList.toggle('selected',tab===button);tab.setAttribute('aria-pressed',String(tab===button));});
  document.querySelectorAll('[data-review-question]').forEach(question=>{question.hidden=question.dataset.reviewQuestion!==button.dataset.reviewSelect;});
}));
const draft=document.querySelector('.answer-placeholder');
if(draft){
  draft.addEventListener('input',()=>{document.getElementById('answerCounter').textContent=draft.value.length+' 字';});
  document.querySelector('[data-action="demo-submit"]')?.addEventListener('click',()=>{
    if(!draft.value.trim()){document.getElementById('answerStatus').textContent='先写下你的回答，再提交预览。';draft.focus();return;}
    openPanel({title:'提交回答 · 本地预览',intro:'确认后演示下一轮追问，不调用模型。',body:'<div id="localAnswerReview" class="answer-review"></div>',confirm:{label:'确认并看下一题',run:()=>{
      const previous=document.querySelector('.previous-answer');
      previous.querySelector('p').textContent=draft.value;
      previous.querySelector('summary>span').textContent='03 · 项目中最棘手的问题';
      draft.value='';document.getElementById('answerCounter').textContent='0 字';
      document.getElementById('activeQuestion').textContent='如果相同的问题再次出现，你会怎样验证这次方案真正有效？';
      document.querySelector('.question-meta>b').innerHTML='04 <small>/ 08</small>';
      document.getElementById('answerStatus').textContent='已切换到下一题示例；上一轮内容可在下方展开查看。';
      document.querySelectorAll('.session-outline li').forEach((li,i)=>{li.classList.toggle('current',i===3);if(i===2){li.classList.add('complete');li.querySelector('small').textContent='已回答';li.querySelector('i').textContent='✓';}if(i===3){li.querySelector('b').textContent='项目追问';li.querySelector('small').textContent='当前问题';}});
      draft.focus();
    }}});
    document.getElementById('localAnswerReview').textContent=draft.value;
  });
}
