(function(){
  var box=document.getElementById("comments"); if(!box) return;
  var slug=box.dataset.slug, API="https://blog-comments.kubobeem.workers.dev/";
  var list=document.getElementById("comment-list"), form=document.getElementById("comment-form");
  function esc(s){var d=document.createElement("div");d.textContent=s;return d.innerHTML;}
  function render(cs){
    list.innerHTML = cs.length ? cs.map(function(c){
      return '<div class="comment"><p class="comment-meta">'+esc(c.name)+' <span>'+esc(c.at.slice(0,10))+'</span></p><p>'+esc(c.body).replace(/\n/g,"<br>")+'</p></div>';
    }).join("") : '<p class="comment-none">まだコメントなし</p>';
  }
  fetch(API+"?slug="+encodeURIComponent(slug)).then(function(r){return r.json();})
    .then(function(d){render(d.comments||[]);}).catch(function(){list.innerHTML='<p class="comment-none">読み込めなかった</p>';});
  form.addEventListener("submit",function(e){
    e.preventDefault();
    var name=form.name.value.trim(), body=form.body.value.trim(); if(!body) return;
    form.querySelector("button").disabled=true;
    fetch(API,{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({slug:slug,name:name,body:body})})
      .then(function(r){return r.json();})
      .then(function(){form.body.value="";return fetch(API+"?slug="+encodeURIComponent(slug));})
      .then(function(r){return r.json();}).then(function(d){render(d.comments||[]);})
      .catch(function(){alert("送れなかった");})
      .finally(function(){form.querySelector("button").disabled=false;});
  });
})();
