// These Akwam title links open the same quality and episode menus as search results.
// Film art from MetaHub by IMDb ID. Egyptian posters from their Akwam pages.
// Additional publisher links identify listings in the public search catalogues.
const catalog = {
  movies: [
    {"name": "Dune: Part Two", "egydead": "dune-part-two-2024-1080p-bluray", "wecima": "dune-part-two-2024-movie", "year": "2024", "url": "https://akwam.ss/movie/9576/dune-part-two-2", "poster": "https://images.metahub.space/poster/medium/tt15239678/img", "backdrop": "https://images.metahub.space/background/medium/tt15239678/img", "logo": "https://images.metahub.space/logo/medium/tt15239678/img"},
    {"name": "The Batman", "egydead": "شاهد-فيلم-the-batman-2022-مترجم", "wecima": "the-batman-2022-movie", "year": "2022", "url": "https://akwam.ss/movie/6094/the-batman-2", "poster": "https://images.metahub.space/poster/medium/tt1877830/img", "backdrop": "https://images.metahub.space/background/medium/tt1877830/img", "logo": "https://images.metahub.space/logo/medium/tt1877830/img"},
    {"name": "Interstellar", "egydead": "interstellar-2014-imax-1080p-bluray", "wecima": "interstellar-2014-movie", "year": "2014", "url": "https://akwam.ss/movie/248/interstellar-2", "poster": "https://images.metahub.space/poster/medium/tt0816692/img", "backdrop": "https://images.metahub.space/background/medium/tt0816692/img", "logo": "https://images.metahub.space/logo/medium/tt0816692/img"},
    {"name": "Oppenheimer", "egydead": "oppenheimer-2023-1080p-bluray", "wecima": "oppenheimer-2023-movie", "year": "2023", "url": "https://akwam.ss/movie/9286/oppenheimer", "poster": "https://images.metahub.space/poster/medium/tt15398776/img", "backdrop": "https://images.metahub.space/background/medium/tt15398776/img", "logo": "https://images.metahub.space/logo/medium/tt15398776/img"},
    {"name": "Blade Runner 2049", "year": "2017", "url": "https://akwam.ss/movie/334/blade-runner-2049", "poster": "https://images.metahub.space/poster/medium/tt1856101/img"},
    {"name": "Inception", "year": "2010", "url": "https://akwam.ss/movie/562/inception-1", "poster": "https://images.metahub.space/poster/medium/tt1375666/img"},
    {"name": "Avatar: The Way of Water", "year": "2022", "url": "https://akwam.ss/movie/7745/avatar-the-way-of-water-16", "poster": "https://images.metahub.space/poster/medium/tt1630029/img"},
    {"name": "Parasite", "year": "2019", "url": "https://akwam.ss/movie/601/parasite", "poster": "https://images.metahub.space/poster/medium/tt6751668/img"},
    {"name": "Whiplash", "year": "2014", "url": "https://akwam.ss/movie/254/whiplash", "poster": "https://images.metahub.space/poster/medium/tt2582802/img"},
    {"name": "Arrival", "year": "2016", "url": "https://akwam.ss/movie/331/arrival", "poster": "https://images.metahub.space/poster/medium/tt2543164/img"},
    {"name": "Gladiator", "year": "2000", "url": "https://akwam.ss/movie/588/gladiator", "poster": "https://images.metahub.space/poster/medium/tt0172495/img"},
    {"name": "The Martian", "year": "2015", "url": "https://akwam.ss/movie/8731/the-martian", "poster": "https://images.metahub.space/poster/medium/tt3659388/img"},
  ],
  series: [
    {"name": "Severance", "wecima": "severance-2022-series", "year": "2022", "url": "https://akwam.ss/series/2784/severance-الموسم-الاول-1", "poster": "https://images.metahub.space/poster/medium/tt11280740/img"},
    {"name": "The Last of Us", "wecima": "the-last-of-us-2023-series", "year": "2023", "url": "https://akwam.ss/series/3911/the-last-of-us-الموسم-الاول", "poster": "https://images.metahub.space/poster/medium/tt3581920/img"},
    {"name": "Peaky Blinders", "year": "2013", "url": "https://akwam.ss/series/85/peaky-blinders-الموسم-الاول", "poster": "https://images.metahub.space/poster/medium/tt2442560/img"},
    {"name": "Wednesday", "year": "2022", "url": "https://akwam.ss/series/3757/wednesday-الموسم-الاول", "poster": "https://images.metahub.space/poster/medium/tt13443470/img"},
    {"name": "Fallout", "year": "2024", "url": "https://akwam.ss/series/4878/fallout-الموسم-الاول", "poster": "https://images.metahub.space/poster/medium/tt12637874/img"},
    {"name": "Shogun", "year": "2024", "url": "https://akwam.ss/series/4792/shogun-الموسم-الاول-1", "poster": "https://images.metahub.space/poster/medium/tt2788316/img"},
    {"name": "Stranger Things", "year": "2016", "url": "https://akwam.ss/series/230/stranger-things-الموسم-الاول", "poster": "https://images.metahub.space/poster/medium/tt4574334/img"},
    {"name": "Chernobyl", "year": "2019", "url": "https://akwam.ss/series/195/chernobyl-الموسم-الاول", "poster": "https://images.metahub.space/poster/medium/tt7366338/img"},
    {"name": "House of the Dragon", "year": "2022", "url": "https://akwam.ss/series/3412/house-of-the-dragon-الموسم-الاول-10", "poster": "https://images.metahub.space/poster/medium/tt11198330/img"},
    {"name": "The Bear", "year": "2022", "url": "https://akwam.ss/series/3234/the-bear-الموسم-الاول", "poster": "https://images.metahub.space/poster/medium/tt14452776/img"},
    {"name": "Sherlock", "year": "2010", "url": "https://akwam.ss/series/69/sherlock-الموسم-الاول", "poster": "https://images.metahub.space/poster/medium/tt1475582/img"},
    {"name": "Dark", "year": "2017", "url": "https://akwam.ss/series/477/dark-الموسم-الاول", "poster": "https://images.metahub.space/poster/medium/tt5753856/img"},
  ],
  egypt: [
    {"name": "كيرة والجن", "imdb": "tt10935956", "wecima": "kira-waljin-2022-movie", "year": "2022", "url": "https://akwam.ss/movie/6721/كيرة-والجن", "poster": "https://img-akwam.dl365s.com/thumb/178x260/uploads/5iUVY.jpg"},
    {"name": "الفيل الأزرق", "imdb": "tt3461252", "wecima": "al-feel-al-azraq-2014-movie", "year": "2014", "url": "https://akwam.ss/movie/227/الفيل-الأزرق-3", "poster": "https://img-akwam.dl365s.com/thumb/178x260/uploads/U8Mvg.jpeg"},
    {"name": "الحريفة", "imdb": "tt30869622", "wecima": "al-harifa-2024-movie", "year": "2024", "url": "https://akwam.ss/movie/9627/الحريفة", "poster": "https://img-akwam.dl365s.com/thumb/178x260/uploads/rls0C.jpg"},
    {"name": "بيت الروبي", "imdb": "tt27873958", "year": "2023", "url": "https://akwam.ss/movie/9031/بيت-الروبي-5", "poster": "https://img-akwam.dl365s.com/thumb/178x260/uploads/7bWIW.jpg"},
    {"name": "تراب الماس", "imdb": "tt4003070", "year": "2018", "url": "https://akwam.ss/movie/6398/تراب-الماس-12", "poster": "https://img-akwam.dl365s.com/thumb/178x260/uploads/P9OeL.jpg"},
    {"name": "كازابلانكا", "imdb": "tt10497826", "year": "2019", "url": "https://akwam.ss/movie/642/كازابلانكا", "poster": "https://img-akwam.dl365s.com/thumb/178x260/uploads/op0AI.jpeg"},
    {"name": "عسل أسود", "imdb": "tt2210441", "year": "2010", "url": "https://akwam.ss/movie/357/عسل-أسود", "poster": "https://img-akwam.dl365s.com/thumb/178x260/uploads/TclGV.jpeg"},
    {"name": "إبراهيم الأبيض", "imdb": "tt1459040", "year": "2009", "url": "https://akwam.ss/movie/395/إبراهيم-الأبيض", "poster": "https://img-akwam.dl365s.com/thumb/178x260/uploads/PR7N5.jpeg"},
    {"name": "صعيدي في الجامعة الأمريكية", "imdb": "tt0389340", "year": "1998", "url": "https://akwam.ss/movie/6426/صعيدي-في-الجامعة-الأمريكية", "poster": "https://img-akwam.dl365s.com/thumb/178x260/uploads/y5OJY.jpg"},
    {"name": "الفيل الأزرق 2", "imdb": "tt10515086", "wecima": "al-feel-al-azraq-2-2019-movie", "year": "2019", "url": "https://akwam.ss/movie/228/الفيل-الأزرق-4", "poster": "https://img-akwam.dl365s.com/thumb/178x260/uploads/RQAe5.jpeg"},
  ],
};
for (const [section, titles] of Object.entries(catalog)) {
    for (const item of titles) {
        item.source = 'akwam';
        item.type = section === 'series' ? 'series' : 'movie';
    }
}
