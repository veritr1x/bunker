package service

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"sync"

	"lunar-tear/server/internal/bunkercache"
	"lunar-tear/server/internal/bunkertext"
	"lunar-tear/server/internal/masterdata"
	"lunar-tear/server/internal/model"
	"lunar-tear/server/internal/store"
	"lunar-tear/server/internal/utils"
	"lunar-tear/server/mobile/unityasset"
)

// Bunker's All in One: the player chooses what it gives, on its Summons
// Details page. The Select box beside "1 time" (summon_select.h in the game)
// opens that page, as Rates does. The choice is any mix of characters, weapon
// types and exact items of them; it is kept in the save (store.AllInOneChoice)
// and the draw takes only from it, each item with the same chance.

// allInOneStore is the save the page reads and changes. The page is known by
// its sessionKey, which the game adds to its web pages, so one player of a
// shared server cannot change another's choice.
type allInOneStore interface {
	ResolveUserId(sessionKey string) (int64, error)
	LoadUser(userId int64) (store.UserState, error)
	UpdateUser(userId int64, mutate func(*store.UserState)) (store.UserState, error)
}

var allInOnePick struct {
	store     allInOneStore
	assetRoot string // the imported game files
	artDir    string // the small pictures made from them
	label     string // the Select box's text, which the game on this device reads
	making    sync.Mutex
}

// SetAllInOnePick turns the choice on; nil: the page only lists the rates.
// label is the file with the Select box's text, or "" when the players are on
// other devices.
func SetAllInOnePick(s allInOneStore, assetRoot, artDir, label string) {
	allInOnePick.store = s
	allInOnePick.assetRoot, allInOnePick.artDir, allInOnePick.label = assetRoot, artDir, label
}

const (
	pickCostume = int32(model.PossessionTypeCostume)
	pickWeapon  = int32(model.PossessionTypeWeapon)
	pickBody    = 16 << 10 // a choice's size at most
)

// allInOneUser is the signed-in player whose game opened the page.
func allInOneUser(r *http.Request) (store.UserState, bool) {
	key := r.URL.Query().Get("sessionKey")
	if allInOnePick.store == nil || key == "" {
		return store.UserState{}, false
	}
	id, err := allInOnePick.store.ResolveUserId(key)
	if err != nil {
		return store.UserState{}, false
	}
	user, err := allInOnePick.store.LoadUser(id)
	return user, err == nil
}

// serveAllInOne answers the page, its pictures and its saves. false: it has
// no player to choose for, and the ordinary details are shown.
func serveAllInOne(w http.ResponseWriter, r *http.Request, t *gameText, title string, pool *masterdata.GachaCatalog, lang string) bool {
	if art := r.URL.Query().Get("art"); art != "" {
		serveAllInOneArt(w, r, art)
		return true
	}
	user, ok := allInOneUser(r)
	if r.Method == http.MethodPost {
		if !ok {
			http.Error(w, "not signed in", http.StatusForbidden)
			return true
		}
		saveAllInOne(w, r, t, pool, user.UserId, lang)
		return true
	}
	if ok {
		writeHTML(w, allInOnePage(t, title, pool, user.Ext.AllInOne))
	}
	return ok
}

// saveAllInOne keeps the page's choice: only items of the pool, in the pool's
// order. Choosing every item of a group is the group.
func saveAllInOne(w http.ResponseWriter, r *http.Request, t *gameText, pool *masterdata.GachaCatalog, userId int64, lang string) {
	var want store.AllInOneChoice
	if json.NewDecoder(io.LimitReader(r.Body, pickBody)).Decode(&want) != nil {
		http.Error(w, "bad choice", http.StatusBadRequest)
		return
	}
	choice, ok := checkAllInOne(pool, want)
	if !ok {
		http.Error(w, "unknown choice", http.StatusBadRequest)
		return
	}
	choice.Lang = lang
	if _, err := allInOnePick.store.UpdateUser(userId, func(u *store.UserState) { u.Ext.AllInOne = choice }); err != nil {
		http.Error(w, "not saved", http.StatusInternalServerError)
		return
	}
	label := allInOneLabel(t, pool, choice)
	writeAllInOneLabel(t.words, label)
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	json.NewEncoder(w).Encode(map[string]string{"label": label})
}

// checkAllInOne keeps the picks the pool has, one for each group. false: some
// were not in it.
func checkAllInOne(pool *masterdata.GachaCatalog, want store.AllInOneChoice) (store.AllInOneChoice, bool) {
	type group struct {
		size, at int
		whole    bool
		items    []int32
	}
	groups := map[[2]int32]*group{}
	asked := map[[2]int32]bool{} // exact items
	for i, p := range want.Picks {
		key := [2]int32{p.Kind, p.Group}
		if groups[key] == nil {
			groups[key] = &group{at: i}
		}
		groups[key].whole = groups[key].whole || len(p.Items) == 0
		for _, id := range p.Items {
			asked[[2]int32{p.Kind, id}] = true
		}
	}
	found, all := 0, 0
	for _, item := range pool.AllInOne {
		g := groups[[2]int32{item.PossessionType, pool.AllInOneGroup(item)}]
		if g == nil {
			continue
		}
		g.size++
		if asked[[2]int32{item.PossessionType, item.PossessionId}] {
			g.items = append(g.items, item.PossessionId)
			found++
		}
	}
	ok := found == len(asked)
	choice := store.AllInOneChoice{Lang: want.Lang}
	for i, p := range want.Picks { // in the order they were picked
		g := groups[[2]int32{p.Kind, p.Group}]
		if g.at != i {
			continue
		}
		pick := store.AllInOnePick{Kind: p.Kind, Group: p.Group}
		switch {
		case g.size == 0:
			ok = false
			continue
		case g.whole || len(g.items) == g.size:
			all += g.size
		case len(g.items) == 0:
			continue
		default:
			pick.Items = g.items
		}
		choice.Picks = append(choice.Picks, pick)
	}
	if all == len(pool.AllInOne) {
		choice.Picks = nil
	}
	return choice, ok
}

// allInOneLabel is a choice in a few words: a group, an exact item, a group
// and how many of it, or how many items a mix has.
func allInOneLabel(t *gameText, pool *masterdata.GachaCatalog, c store.AllInOneChoice) string {
	c, _ = checkAllInOne(pool, c)
	switch len(c.Picks) {
	case 0:
		return t.words.T("ingame.select.everything", nil)
	case 1:
	default:
		return t.words.Count("ingame.select.chosen", int64(len(pool.AllInOneFor(c))), nil)
	}
	p := c.Picks[0]
	switch len(p.Items) {
	case 0:
		return t.allInOneGroup(p.Kind, p.Group)
	case 1:
		return t.itemName(masterdata.GachaPoolItem{PossessionType: p.Kind, PossessionId: p.Items[0]})
	}
	return t.words.T("ingame.select.some", map[string]string{"group": t.allInOneGroup(p.Kind, p.Group), "n": t.words.Number(int64(len(p.Items)))})
}

// The texts' keys are written whole: test_bunker_catalogue.py looks for them.
var pickWeaponTypes = map[int32]string{
	1: "ingame.filter.short_sword", 2: "ingame.filter.spear", 3: "ingame.filter.long_sword",
	4: "ingame.filter.fists", 5: "ingame.filter.staff", 6: "ingame.filter.gun",
}

// allInOneGroup names a character or a weapon type.
func (t *gameText) allInOneGroup(kind, group int32) string {
	id := strconv.Itoa(int(group))
	if kind == pickCostume {
		if name := t.text("character.name." + id); name != "" {
			return name
		}
		return t.words.T("ingame.select.character_id", map[string]string{"id": id})
	}
	if name := t.text("ui.Outgame.WeaponType." + id); name != "" {
		return name
	}
	return t.words.T(pickWeaponTypes[group], nil)
}

// writeAllInOneLabel leaves the Select box's two lines for the game. It is
// written whole, then renamed: the game may read it at any moment.
func writeAllInOneLabel(words *bunkertext.Texts, label string) {
	path := allInOnePick.label
	if path == "" {
		return
	}
	text := words.T("ingame.select.title", nil) + "\n" + label + "\n"
	if old, err := os.ReadFile(path); err == nil && string(old) == text {
		return
	}
	if os.WriteFile(path+".tmp", []byte(text), 0o600) == nil {
		os.Rename(path+".tmp", path)
	}
}

// showAllInOneChoice tells the game the player's choice as Summons opens.
func showAllInOneChoice(user *store.UserState) {
	if allInOnePick.label == "" || bunkerHolder == nil {
		return
	}
	pool := bunkerHolder.Get().GachaPool
	if pool == nil {
		return
	}
	lang := user.Ext.AllInOne.Lang
	if lang == "" {
		lang = "en"
	}
	t := openGameText()
	defer t.close()
	t.words = bunkertext.For(lang)
	writeAllInOneLabel(t.words, allInOneLabel(t, pool, user.Ext.AllInOne))
}

type pickItem struct {
	Id    int32  `json:"id"`
	Stars string `json:"stars"`
	Name  string `json:"name"`
}

type pickGroup struct {
	Kind  int32      `json:"kind"`
	Id    int32      `json:"id"`
	Name  string     `json:"name"`
	Items []pickItem `json:"items"`
}

// allInOneGroups is the pool by character and weapon type: characters in the
// Library's order, weapon types in the game's, the highest rarity first.
func allInOneGroups(t *gameText, pool *masterdata.GachaCatalog) []pickGroup {
	items := slices.Clone(pool.AllInOne)
	slices.SortStableFunc(items, func(a, b masterdata.GachaPoolItem) int { return int(b.RarityType) - int(a.RarityType) })
	members := map[[2]int32][]pickItem{}
	for _, item := range items {
		key := [2]int32{item.PossessionType, pool.AllInOneGroup(item)}
		members[key] = append(members[key], pickItem{item.PossessionId, stars(item.RarityType), t.itemName(item)})
	}
	var characters, types []pickGroup
	for _, item := range pool.AllInOne {
		key := [2]int32{item.PossessionType, pool.AllInOneGroup(item)}
		if members[key] == nil {
			continue
		}
		group := pickGroup{key[0], key[1], t.allInOneGroup(key[0], key[1]), members[key]}
		delete(members, key)
		if key[0] == pickCostume {
			characters = append(characters, group)
		} else {
			types = append(types, group)
		}
	}
	slices.SortFunc(types, func(a, b pickGroup) int { return int(a.Id - b.Id) })
	return append(characters, types...)
}

// pickPageTexts are the words the page's script uses, by its short names.
var pickPageTexts = map[string]string{
	"everything":     "ingame.select.everything",
	"characters":     "ingame.select.characters",
	"weapons":        "ingame.select.weapons",
	"pick_character": "ingame.select.pick_character",
	"pick_type":      "ingame.select.pick_type",
	"pick_costumes":  "ingame.select.pick_costumes",
	"pick_weapons":   "ingame.select.pick_weapons",
	"back":           "ingame.select.back",
	"all":            "ingame.select.all",
	"now":            "ingame.select.now",
	"reset":          "ingame.select.reset",
	"some":           "ingame.select.some",
	"each":           "ingame.select.each",
	"failed":         "ingame.select.failed",
	"search":         "ingame.select.search",
	"none_found":     "ingame.select.none_found",
	"rate":           "ingame.select.rate",
}

func allInOnePage(t *gameText, title string, pool *masterdata.GachaCatalog, choice store.AllInOneChoice) string {
	choice, _ = checkAllInOne(pool, choice) // without what this game version lacks
	groups := allInOneGroups(t, pool)
	words := t.words
	chosen := make([]string, len(pool.AllInOne)+1)
	for n := range chosen {
		chosen[n] = words.Count("ingame.select.chosen", int64(n), nil)
	}
	text := map[string]string{}
	for name, key := range pickPageTexts {
		text[name] = words.T(key, map[string]string{"n": "{n}", "choice": "{choice}", "group": "{group}", "rate": "{rate}"})
	}
	text["everything_info"] = words.T("ingame.summons.all_in_one", map[string]string{"count": words.Number(int64(len(pool.AllInOne)))})
	data, _ := json.Marshal(map[string]any{ // json escapes <, > and &, so it is safe inside the script
		"groups": groups, "choice": choice, "text": text, "chosen": chosen, "costume": pickCostume, "total": len(pool.AllInOne),
	})
	return `<!DOCTYPE html><html lang="` + escText.Replace(words.Language()) + `"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>` +
		escText.Replace(title) + `</title><style>` + allInOneCSS + `</style></head><body><div id="top"></div><div id="list"></div><script>var D=` + string(data) + `;` + allInOneJS + `</script></body></html>`
}

// The web view is about 850 CSS pixels wide on a phone held sideways.
const allInOneCSS = `*{box-sizing:border-box}
body{margin:0;padding:12px 16px 20px;font:14px/1.4 Menu,"Noto Sans","Hiragino Sans",system-ui,sans-serif;background:#d8d4c2;color:#3a372e;-webkit-text-size-adjust:100%;-webkit-user-select:none;user-select:none}
button,input{font:inherit;color:inherit;border:1px solid #8f8b7a;background:#e3dfce;border-radius:0;-webkit-appearance:none;margin:0;-webkit-tap-highlight-color:transparent}
.bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px}.bar button{padding:5px 14px}.bar .name{flex:1;font-size:17px}
.on,.bar button.on{background:#4b4341;color:#e6e2cf;border-color:#4b4341}
input{width:130px;padding:5px 8px;-webkit-user-select:text;user-select:text}
.now{margin:9px 0 1px;font-size:15px}.k{margin:0 0 9px;color:#6b6758;font-size:13px}.bad{color:#8b2a1e}
table{border-collapse:collapse;width:100%}td{border-bottom:1px solid #a29f8f;padding:5px 4px}td.n{text-align:right}
.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(86px,1fr));gap:6px}.g.items{grid-template-columns:repeat(auto-fill,minmax(106px,1fr))}
.c{position:relative;padding:5px 2px 4px;height:84px;text-align:center;overflow:hidden}.items .c{height:116px}
.c span{display:flex;height:50px;align-items:center;justify-content:center}.items .c span{height:76px}
.c img{max-height:100%;max-width:96%}.c b{display:block;margin-top:2px;font-weight:400;font-size:12px;line-height:15px;max-height:30px;overflow:hidden}
.items .c b{font-size:11px;line-height:13px;height:26px;display:flex;align-items:center;justify-content:center}
.c i{position:absolute;left:5px;top:3px;font-style:normal;font-size:11px;opacity:.75}
.c em,.k2 em{position:absolute;right:4px;top:4px;width:15px;height:15px;border:1px solid #8f8b7a;background:#e3dfce;color:#3a372e;font:normal 12px/13px sans-serif;pointer-events:none}
.t{position:relative}.t .c{width:100%;height:92px}.t .c.part{background:#b9b39f}
.t .k2{position:absolute;right:0;top:0;width:44px;height:44px;border:0;background:none;padding:0}
.t .k2 em{right:5px;top:5px;width:20px;height:20px;font-size:16px;line-height:18px}`

// The page is one document: the game's web view hands any page load from a
// tap to the system browser. Saves go one at a time and the last choice wins.
const allInOneJS = `
(function(){
// picks: group key -> ids, every id of the group when it is whole. Order is the order picked.
var T=D.text,groups={},picks={},order=[];
function key(g){return g.kind+':'+g.id}
D.groups.forEach(function(g){groups[key(g)]=g});
(D.choice.picks||[]).forEach(function(p){var k=p.kind+':'+p.group;set(k,p.items||ids(groups[k]))});
var tab=!order.length?0:groups[order[0]].kind===D.costume?1:2,open=null,query='',star='',saving=false,again=false,failed=false;
var base=location.pathname.replace(/\/(gacha|information)[^]*$/,'')+'/gacha-details'+location.search;
if(!/^\/web\//.test(base))base='/web/'+(location.pathname.split('/')[1]||'en')+'/gacha-details'+location.search;
if(!/[?&]gachaId=/.test(base))base+=(base.indexOf('?')<0?'?':'&')+'gachaId=9800001';
function ids(g){return g.items.map(function(i){return i.id})}
function set(k,list){
  var at=order.indexOf(k);
  if(list.length){picks[k]=list;if(at<0)order.push(k)}else{delete picks[k];if(at>=0)order.splice(at,1)}
}
function has(g){return picks[key(g)]||[]}
function count(){return order.reduce(function(n,k){return n+picks[k].length},0)}
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e}
function put(text,v){return text.replace(/\{(\w+)\}/g,function(m,k){return v[k]===undefined?m:v[k]})}
function label(){
  var n=count();
  if(!n||n===D.total)return T.everything;
  if(order.length>4)return D.chosen[n]; // the first tab lists them
  return order.map(function(k){
    var g=groups[k],p=picks[k];
    if(p.length===g.items.length)return g.name;
    if(p.length===1)return g.items.filter(function(i){return i.id===p[0]})[0].name;
    return put(T.some,{group:g.name,n:p.length});
  }).join(', ');
}
function save(){
  if(saving){again=true;return}
  saving=true;
  var body={picks:order.map(function(k){var g=groups[k];return{kind:g.kind,group:g.id,items:picks[k].length===g.items.length?[]:picks[k]}})};
  fetch(base,{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(function(r){
    if(!r.ok)throw 0;return r.json()}).then(function(){done(false)},function(){done(true)});
}
function done(bad){saving=false;failed=bad;if(again){again=false;save()}top()}
function change(g,list){set(key(g),list);save();draw()}
function art(kind,id,face){var s=el('span'),i=el('img');i.loading='lazy';i.alt='';i.onerror=function(){i.style.visibility='hidden'};
  i.src=base.split('?')[0]+'?gachaId=9800001&art='+(face?'h':kind===D.costume?'c':'w')+id;s.appendChild(i);return s}
function button(text,on,tap){var b=el('button',on?'on':'',text);b.type='button';b.onclick=tap;return b}
function all(g){var whole=has(g).length===g.items.length;return button(put(T.all,{n:g.items.length}),whole,function(){change(g,whole?[]:ids(g))})}
function top(){
  var box=document.getElementById('top'),bar=el('div','bar'),old=document.activeElement&&document.activeElement.tagName==='INPUT',n=count();
  if(old)bar=box.firstChild;box.textContent='';
  if(!old){
    if(open){
      var g=open;
      bar.appendChild(button('‹ '+T.back,false,function(){open=null;draw(true)}));
      bar.appendChild(el('span','name',g.name));
      if(g.items.length>24){
        var stars=[];g.items.forEach(function(i){if(stars.indexOf(i.stars)<0)stars.push(i.stars)});
        if(stars.length>1)stars.forEach(function(s){bar.appendChild(button(s,star===s,function(){star=star===s?'':s;draw()}))});
        var q=el('input');q.type='search';q.placeholder=T.search;q.value=query;q.oninput=function(){query=q.value;list()};bar.appendChild(q);
      }
      bar.appendChild(all(g));
    }else{
      // The first tab lists what the summons give. Looking at it changes nothing.
      [n?D.chosen[n]:T.everything,T.characters,T.weapons].forEach(function(name,i){bar.appendChild(button(name,tab===i,function(){tab=i;draw(true)}))});
      if(n){bar.appendChild(el('span','name',''));bar.appendChild(button(T.reset,false,function(){picks={};order=[];save();draw(true)}))}
    }
  }
  box.appendChild(bar);
  var now=el('p','now',put(T.now,{choice:label()})+' '),rate=(100/(n||D.total)).toFixed(3).replace(/\.?0+$/,'');
  now.appendChild(el('span','k',put(T.each,{rate:rate})));box.appendChild(now);
  var costumes=open?open.kind===D.costume:tab===1;
  var info=open?(costumes?T.pick_costumes:T.pick_weapons):tab===0?(n?'':T.everything_info):costumes?T.pick_character:T.pick_type;
  if(failed)box.appendChild(el('p','k bad',T.failed));else if(info)box.appendChild(el('p','k',info));
}
function list(){
  var box=document.getElementById('list'),g=el('div','g'+(open?' items':''));box.textContent='';
  if(open){
    var q=query.toLowerCase(),mine=has(open);
    open.items.forEach(function(item){
      if(star&&item.stars!==star||q&&item.name.toLowerCase().indexOf(q)<0)return;
      var on=mine.indexOf(item.id)>=0,c=button('',on,function(){toggle(item.id)});c.className='c'+(on?' on':'');
      c.appendChild(art(open.kind,item.id));c.appendChild(el('b','',item.name));c.appendChild(el('i','',item.stars));c.appendChild(el('em','',on?'✓':''));g.appendChild(c)});
    if(!g.firstChild)g=el('p','k',T.none_found);
  }else if(tab)D.groups.forEach(function(group){
    if((group.kind===D.costume)!==(tab===1))return;
    var n=has(group).length,size=group.items.length,t=el('div','t'),c=button('',false,function(){open=group;query=star='';draw(true)});
    c.className='c'+(n===size?' on':n?' part':'');
    c.appendChild(tab===1?art(group.kind,group.id,true):art(group.kind,group.items[0].id));
    c.appendChild(el('b','',group.name));c.appendChild(el('i','',n&&n<size?n+'/'+size:size));t.appendChild(c);
    var tick=button('',false,function(){change(group,n===size?[]:ids(group))});tick.className='k2';tick.setAttribute('aria-label',group.name);
    tick.appendChild(el('em','',n===size?'✓':n?'–':''));t.appendChild(tick);g.appendChild(t)});
  else{ // what is drawn, as the other summons' details list theirs
    g=el('table');var some=count(),each=put(T.rate,{rate:(100/(some||D.total)).toFixed(3)});
    D.groups.forEach(function(group){var mine=has(group);group.items.forEach(function(item){
      if(some&&mine.indexOf(item.id)<0)return;
      var row=el('tr');row.appendChild(el('td','',item.stars+' '+item.name));row.appendChild(el('td','k',group.name));row.appendChild(el('td','n',each));g.appendChild(row)})});
  }
  box.appendChild(g);
}
function toggle(id){
  var items=has(open).slice(),at=items.indexOf(id);
  if(at<0)items.push(id);else items.splice(at,1);
  if(document.activeElement)document.activeElement.blur();
  change(open,items);
}
function draw(up){top();list();if(up)window.scrollTo(0,0)}
draw();
// The game's own lettering, where its files are at hand. It has no Simplified Chinese.
if(window.FontFace&&!/^zh/.test(document.documentElement.lang)){
  var font=new FontFace('Menu','url("'+base.split('?')[0]+'?gachaId=9800001&art=font")');
  font.load().then(function(f){document.fonts.add(f)},function(){});
}
})();`

// The pictures: a character's face (h), a costume (c) or a weapon (w), small
// and kept beside the save, made from the player's own game files when a tile
// first shows. A partial import has no file for some; the tile keeps its name.
var allInOneArt = regexp.MustCompile(`^([hcw])([0-9]{1,9})$`)

const allInOneArtSide = 192

var allInOneCostumeAssets = bunkercache.Value(func() map[int32]string {
	assets := map[int32]string{}
	if rows, err := utils.ReadTable[masterdata.EntityMCostume]("m_costume"); err == nil {
		for _, c := range rows {
			assets[c.CostumeId] = fmt.Sprintf("ch%03d%03d", c.ActorSkeletonId, c.AssetVariationId)
		}
	}
	return assets
})

func allInOneBundle(kind string, id int32) string {
	switch kind {
	case "h":
		if id == 100001 { // 2P has only an actor icon (mobile/filter_portraits.go)
			return "actor/ch001003/ch001003_01_actor_icon"
		}
		if id == 1004 { // Levania's first face is all but Fio's; the second is the monster's
			id = 1005
		}
		name := fmt.Sprintf("character%06d", id)
		return "character/" + name + "/" + name + "_standard"
	case "c":
		if asset := allInOneCostumeAssets()[id]; asset != "" {
			return "costume/" + asset + "/" + asset + "_standard"
		}
	case "w":
		if asset, _, _ := strings.Cut(weaponAssets()[id], "."); asset != "" {
			return "weapon/" + asset + "/" + asset + "_standard"
		}
	}
	return ""
}

func serveAllInOneArt(w http.ResponseWriter, r *http.Request, art string) {
	if art == "font" {
		font := gameMenuFont()
		if font == nil {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "font/otf")
		w.Header().Set("Cache-Control", "max-age=86400")
		w.Write(font)
		return
	}
	m := allInOneArt.FindStringSubmatch(art)
	if m == nil || allInOnePick.assetRoot == "" {
		http.NotFound(w, r)
		return
	}
	id, _ := strconv.ParseInt(m[2], 10, 32)
	bundle := allInOneBundle(m[1], int32(id))
	if bundle == "" {
		http.NotFound(w, r)
		return
	}
	path := filepath.Join(allInOnePick.artDir, fmt.Sprintf("%s%d.png", m[1], id))
	if !makeAllInOneArt(bundle, path, m[1] == "h") {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Content-Type", "image/png")
	w.Header().Set("Cache-Control", "max-age=86400")
	http.ServeFile(w, r, path)
}

func makeAllInOneArt(bundle, path string, face bool) bool {
	base := filepath.Join(allInOnePick.assetRoot, "assets", "revisions", "0")
	src := filepath.Join(base, runtime.GOOS, "assetbundle", "ui", filepath.FromSlash(bundle)+".assetbundle")
	info, err := os.Stat(src)
	for _, folder := range []string{"", "android", "ios"} {
		if err == nil {
			break
		}
		src = filepath.Join(base, folder, "assetbundle", "ui", filepath.FromSlash(bundle)+".assetbundle")
		info, err = os.Stat(src)
	}
	if err != nil || !info.Mode().IsRegular() {
		return false
	}
	allInOnePick.making.Lock() // one at a time: a page of tiles asks for many at once, beside a running game
	defer allInOnePick.making.Unlock()
	if old, err := os.Stat(path); err == nil && old.Size() > 0 && !old.ModTime().Before(info.ModTime()) {
		return true
	}
	tex, err := unityasset.LargestTexture(src)
	if err != nil {
		return false
	}
	tex = tex.Trim()
	if face && tex.Height > tex.Width { // the actor icon has a longer bust below the face
		tex.Height = tex.Width
		tex.RGBA = tex.RGBA[:tex.Width*tex.Height*4]
	}
	return tex.Shrink(allInOneArtSide).WritePNG(path) == nil
}
