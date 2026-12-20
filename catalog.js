// These Akwam title links open the same quality and episode menus as search results.
// Film art from MetaHub by IMDb ID. Egyptian posters from their Akwam pages.
// Additional publisher links identify listings in the public search catalogues.
const catalog = {
  movies: [
    {"name": "Dune: Part Two", "egydead": "dune-part-two-2024-1080p-bluray", "wecima": "dune-part-two-2024-movie", "year": "2024", "url": "https://akwam.ss/movie/9576/dune-part-two-2", "poster": "/artwork/tt15239678-poster.jpg", "backdrop": "/artwork/tt15239678-background.jpg", "logo": "/artwork/tt15239678-logo.png"},
    {"name": "The Batman", "egydead": "شاهد-فيلم-the-batman-2022-مترجم", "wecima": "the-batman-2022-movie", "year": "2022", "url": "https://akwam.ss/movie/6094/the-batman-2", "poster": "/artwork/tt1877830-poster.jpg", "backdrop": "/artwork/tt1877830-background.jpg", "logo": "/artwork/tt1877830-logo.png"},
    {"name": "Interstellar", "egydead": "interstellar-2014-imax-1080p-bluray", "wecima": "interstellar-2014-movie", "year": "2014", "url": "https://akwam.ss/movie/248/interstellar-2", "poster": "/artwork/tt0816692-poster.webp", "backdrop": "/artwork/tt0816692-background.jpg", "logo": "/artwork/tt0816692-logo.png"},
    {"name": "Oppenheimer", "egydead": "oppenheimer-2023-1080p-bluray", "wecima": "oppenheimer-2023-movie", "year": "2023", "url": "https://akwam.ss/movie/9286/oppenheimer", "poster": "/artwork/tt15398776-poster.jpg", "backdrop": "/artwork/tt15398776-background.jpg", "logo": "/artwork/tt15398776-logo.png"},
    {"name": "Blade Runner 2049", "year": "2017", "url": "https://akwam.ss/movie/334/blade-runner-2049", "poster": "/artwork/tt1856101-poster.webp"},
    {"name": "Inception", "year": "2010", "url": "https://akwam.ss/movie/562/inception-1", "poster": "/artwork/tt1375666-poster.webp"},
    {"name": "Avatar: The Way of Water", "year": "2022", "url": "https://akwam.ss/movie/7745/avatar-the-way-of-water-16", "poster": "/artwork/tt1630029-poster.jpg"},
    {"name": "Parasite", "year": "2019", "url": "https://akwam.ss/movie/601/parasite", "poster": "/artwork/tt6751668-poster.webp"},
    {"name": "Whiplash", "year": "2014", "url": "https://akwam.ss/movie/254/whiplash", "poster": "/artwork/tt2582802-poster.jpg"},
    {"name": "Arrival", "year": "2016", "url": "https://akwam.ss/movie/331/arrival", "poster": "/artwork/tt2543164-poster.jpg"},
    {"name": "Gladiator", "year": "2000", "url": "https://akwam.ss/movie/588/gladiator", "poster": "/artwork/tt0172495-poster.webp"},
    {"name": "The Martian", "year": "2015", "url": "https://akwam.ss/movie/8731/the-martian", "poster": "/artwork/tt3659388-poster.webp"},
  ],
  series: [
    {"name": "Severance", "wecima": "severance-2022-series", "year": "2022", "url": "https://akwam.ss/series/2784/severance-الموسم-الاول-1", "poster": "/artwork/tt11280740-poster.jpg"},
    {"name": "The Last of Us", "wecima": "the-last-of-us-2023-series", "year": "2023", "url": "https://akwam.ss/series/3911/the-last-of-us-الموسم-الاول", "poster": "/artwork/tt3581920-poster.jpg"},
    {"name": "Peaky Blinders", "year": "2013", "url": "https://akwam.ss/series/85/peaky-blinders-الموسم-الاول", "poster": "/artwork/tt2442560-poster.jpg"},
    {"name": "Wednesday", "year": "2022", "url": "https://akwam.ss/series/3757/wednesday-الموسم-الاول", "poster": "/artwork/tt13443470-poster.jpg"},
    {"name": "Fallout", "year": "2024", "url": "https://akwam.ss/series/4878/fallout-الموسم-الاول", "poster": "/artwork/tt12637874-poster.webp"},
    {"name": "Shogun", "year": "2024", "url": "https://akwam.ss/series/4792/shogun-الموسم-الاول-1", "poster": "/artwork/tt2788316-poster.webp"},
    {"name": "Stranger Things", "year": "2016", "url": "https://akwam.ss/series/230/stranger-things-الموسم-الاول", "poster": "/artwork/tt4574334-poster.jpg"},
    {"name": "Chernobyl", "year": "2019", "url": "https://akwam.ss/series/195/chernobyl-الموسم-الاول", "poster": "/artwork/tt7366338-poster.jpg"},
    {"name": "House of the Dragon", "year": "2022", "url": "https://akwam.ss/series/3412/house-of-the-dragon-الموسم-الاول-10", "poster": "/artwork/tt11198330-poster.webp"},
    {"name": "The Bear", "year": "2022", "url": "https://akwam.ss/series/3234/the-bear-الموسم-الاول", "poster": "/artwork/tt14452776-poster.webp"},
    {"name": "Sherlock", "year": "2010", "url": "https://akwam.ss/series/69/sherlock-الموسم-الاول", "poster": "/artwork/tt1475582-poster.webp"},
    {"name": "Dark", "year": "2017", "url": "https://akwam.ss/series/477/dark-الموسم-الاول", "poster": "/artwork/tt5753856-poster.webp"},
  ],
  egypt: [
    {"name": "كيرة والجن", "wecima": "kira-waljin-2022-movie", "year": "2022", "url": "https://akwam.ss/movie/6721/كيرة-والجن", "poster": "/artwork/6721-poster.jpg"},
    {"name": "الفيل الأزرق", "wecima": "al-feel-al-azraq-2014-movie", "year": "2014", "url": "https://akwam.ss/movie/227/الفيل-الأزرق-3", "poster": "/artwork/227-poster.jpg"},
    {"name": "الحريفة", "wecima": "al-harifa-2024-movie", "year": "2024", "url": "https://akwam.ss/movie/9627/الحريفة", "poster": "/artwork/9627-poster.jpg"},
    {"name": "بيت الروبي", "year": "2023", "url": "https://akwam.ss/movie/9031/بيت-الروبي-5", "poster": "/artwork/9031-poster.jpg"},
    {"name": "تراب الماس", "year": "2018", "url": "https://akwam.ss/movie/6398/تراب-الماس-12", "poster": "/artwork/6398-poster.jpg"},
    {"name": "كازابلانكا", "year": "2019", "url": "https://akwam.ss/movie/642/كازابلانكا", "poster": "/artwork/642-poster.jpg"},
    {"name": "عسل أسود", "year": "2010", "url": "https://akwam.ss/movie/357/عسل-أسود", "poster": "/artwork/357-poster.jpg"},
    {"name": "إبراهيم الأبيض", "year": "2009", "url": "https://akwam.ss/movie/395/إبراهيم-الأبيض", "poster": "/artwork/395-poster.jpg"},
    {"name": "صعيدي في الجامعة الأمريكية", "year": "1998", "url": "https://akwam.ss/movie/6426/صعيدي-في-الجامعة-الأمريكية", "poster": "/artwork/6426-poster.jpg"},
    {"name": "الفيل الأزرق 2", "wecima": "al-feel-al-azraq-2-2019-movie", "year": "2019", "url": "https://akwam.ss/movie/228/الفيل-الأزرق-4", "poster": "/artwork/228-poster.jpg"},
  ],
};
for (const [section, titles] of Object.entries(catalog)) {
    for (const item of titles) {
        item.source = 'akwam';
        item.type = section === 'series' ? 'series' : 'movie';
    }
}
