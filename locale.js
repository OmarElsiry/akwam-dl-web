// Translate interface copy only. Titles, publisher names and search terms keep
// their original spelling and choose their own direction with bdi/dir=auto.
const languageKey = 'lazyusLanguage';
let isArabic = /^ar\b/i.test(navigator.language);
try {
    const preference = localStorage.getItem(languageKey);
    if (['en','ar'].includes(preference)) isArabic = preference === 'ar';
} catch { /* The switch still works for this tab. */ }

const tr = (english, arabic) => isArabic ? arabic : english;
const labels = {
    Browse:'تصفّح', Search:'بحث', 'Search movies and series':'ابحث عن فيلم أو مسلسل',
    'Clear search':'مسح البحث', 'Search source':'مصدر البحث', Library:'مكتبتي',
    'Support this project':'ادعم الموقع', 'Content type':'نوع المحتوى', 'Sort by':'الترتيب',
    'Search results':'نتائج البحث', 'Go back':'رجوع', 'Toggle theater width':'تغيير عرض المشغّل',
    'Share title':'مشاركة العنوان', 'Share this title':'مشاركة هذا العنوان', Close:'إغلاق',
    'Loading details':'جارٍ تحميل التفاصيل', 'Share library':'مشاركة المكتبة',
    'Share favorites list':'مشاركة المكتبة', 'Find a saved title':'ابحث في مكتبتك',
    'Back to top':'العودة إلى أعلى الصفحة', 'Search movies & series':'ابحث عن فيلم أو مسلسل',
    'Binance QR Code':'رمز QR لحساب Binance', 'USDT QR Code':'رمز QR لعنوان USDT'
};
const interfaceCopy = [];
for (const node of document.querySelectorAll('[data-ar]')) {
    const english = node.textContent;
    interfaceCopy.push(() => { node.textContent = tr(english, node.dataset.ar); });
}
for (const key of ['aria-label', 'title', 'placeholder', 'alt']) {
    for (const node of document.querySelectorAll('[' + key + ']')) {
        const english = node.getAttribute(key);
        if (Object.hasOwn(labels, english)) {
            interfaceCopy.push(() => node.setAttribute(key, tr(english, labels[english])));
        }
    }
}

function setLanguage(arabic) {
    isArabic = arabic;
    document.documentElement.lang = tr('en','ar');
    document.documentElement.dir = tr('ltr','rtl');
    interfaceCopy.forEach(update => update());
    const button = document.getElementById('languageBtn');
    button.lang = tr('ar','en');
    button.title = tr('العربية','English');
    button.setAttribute('aria-label', tr('عربي · العربية','EN · English'));
    button.querySelector('span').textContent = tr('عربي','EN');
}
setLanguage(isArabic);
