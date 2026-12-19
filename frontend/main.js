// Subtle cursor light on the landing page only.
const glow = document.getElementById('glow');
if (glow && matchMedia('(pointer:fine)').matches) {
  addEventListener('pointermove', e => {
    glow.style.left = e.clientX + 'px';
    glow.style.top = e.clientY + 'px';
  }, {passive: true});
}
// Seamless ticker: duplicate content once.
const ticker = document.getElementById('ticker');
if (ticker) ticker.innerHTML += ticker.innerHTML;
// Scroll reveal.
const io = new IntersectionObserver(es => es.forEach(e => {
  if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
}), {threshold: 0.12});
document.querySelectorAll('.reveal').forEach(el => io.observe(el));
// Hero demo loop: cycle sample questions.
const samples = [
  ['Notice period kitna hai?',
   'Notice period <b>30 din</b> ka hai — either party ko written notice dena hoga. <span class="cite">[1]</span>'],
  ['Rent kab badhega?',
   'Rent har saal <b>5%</b> badhega, agreement ki anniversary par. <span class="cite">[1]</span>'],
  ['What is the pet policy?',
   '<b>Not found in your documents.</b> Is agreement me pet policy ka koi clause nahi hai.']
];
const q = document.getElementById('demo-q'), a = document.getElementById('demo-a');
if (q && a && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
  let i = 0;
  setInterval(() => { i = (i + 1) % samples.length;
    q.textContent = samples[i][0]; a.innerHTML = samples[i][1]; }, 4200);
}
