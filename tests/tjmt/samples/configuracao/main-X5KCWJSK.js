d-subtitle-text-tracking, var(--%NS%mat-sys-title-medium-tracking));
  font-weight: var(--%NS%mat-card-subtitle-text-weight, var(--%NS%mat-sys-title-medium-weight));
}

.mat-mdc-card-title,
.mat-mdc-card-subtitle {
  display: block;
  margin: 0;
}
.mat-mdc-card-avatar ~ .mat-mdc-card-header-text .mat-mdc-card-title,
.mat-mdc-card-avatar ~ .mat-mdc-card-header-text .mat-mdc-card-subtitle {
  padding: 16px 16px 0;
}

.mat-mdc-card-header {
  display: flex;
  padding: 16px 16px 0;
}

.mat-mdc-card-content {
  display: block;
  padding: 0 16px;
}
.mat-mdc-card-content:first-child {
  padding-top: 16px;
}
.mat-mdc-card-content:last-child {
  padding-bottom: 16px;
}

.mat-mdc-card-title-group {
  display: flex;
  justify-content: space-between;
  width: 100%;
}

.mat-mdc-card-avatar {
  height: 40px;
  width: 40px;
  border-radius: 50%;
  flex-shrink: 0;
  margin-bottom: 16px;
  object-fit: cover;
}
.mat-mdc-card-avatar ~ .mat-mdc-card-header-text .mat-mdc-card-subtitle,
.mat-mdc-card-avatar ~ .mat-mdc-card-header-text .mat-mdc-card-title {
  line-height: normal;
}

.mat-mdc-card-sm-image {
  width: 80px;
  height: 80px;
}

.mat-mdc-card-md-image {
  width: 112px;
  height: 112px;
}

.mat-mdc-card-lg-image {
  width: 152px;
  height: 152px;
}

.mat-mdc-card-xl-image {
  width: 240px;
  height: 240px;
}

.mat-mdc-card-subtitle ~ .mat-mdc-card-title,
.mat-mdc-card-title ~ .mat-mdc-card-subtitle,
.mat-mdc-card-header .mat-mdc-card-header-text .mat-mdc-card-title,
.mat-mdc-card-header .mat-mdc-card-header-text .mat-mdc-card-subtitle,
.mat-mdc-card-title-group .mat-mdc-card-title,
.mat-mdc-card-title-group .mat-mdc-card-subtitle {
  padding-top: 0;
}

.mat-mdc-card-content > :last-child:not(.mat-mdc-card-footer) {
  margin-bottom: 0;
}

.mat-mdc-card-actions-align-end {
  justify-content: flex-end;
}
`],encapsulation:2})})()}return e})();var Whe=(()=>{class e{static ɵfac=function(r){return new(r||e)};static ɵdir=H({type:e,selectors:[[`mat-card-title`],[``,`mat-card-title`,``],[``,`matCardTitle`,``]],hostAttrs:[1,`mat-mdc-card-title`]})}return e})();var Ghe=(()=>{class e{static ɵfac=function(r){return new(r||e)};static ɵdir=H({type:e,selectors:[[`mat-card-content`]],hostAttrs:[1,`mat-mdc-card-content`]})}return e})();var qhe=(()=>{class e{static ɵfac=function(r){return new(r||e)};static ɵdir=H({type:e,selectors:[[`mat-card-subtitle`],[``,`mat-card-subtitle`,``],[``,`matCardSubtitle`,``]],hostAttrs:[1,`mat-mdc-card-subtitle`]})}return e})();var Yhe=(()=>{class e{static ɵfac=function(r){return new(r||e)};static ɵcmp=(function(){let t=[[[``,`mat-card-avatar`,``],[``,`matCardAvatar`,``]],[[`mat-card-title`],[`mat-card-subtitle`],[``,`mat-card-title`,``],[``,`mat-card-subtitle`,``],[``,`matCardTitle`,``],[``,`matCardSubtitle`,``]],`*`];return ze$1({type:e,selectors:[[`mat-card-header`]],hostAttrs:[1,`mat-mdc-card-header`],ngContentSelectors:[`[mat-card-avatar], [matCardAvatar]`,`mat-card-title, mat-card-subtitle,
      [mat-card-title], [mat-card-subtitle],
      [matCardTitle], [matCardSubtitle]`,`*`],decls:4,vars:0,consts:[[1,`mat-mdc-card-header-text`]],template:function(o,s){o&1&&(Vt$1(t),De(0),qt(1,`div`,0),De(2,1),rn(),De(3,2))},encapsulation:2})})()}return e})();var Khe=(()=>{class e{static ɵfac=function(r){return new(r||e)};static ɵmod=Ae$2({type:e});static ɵinj=Ne({imports:[Yt$2]})}return e})();var GR=class e{_breadcrumbs$=new mt$2([{titulo:``,urlNavegacao:`/`}]);breadcrumbs$=this._breadcrumbs$.asObservable();setBreadcrumbs(n){this._breadcrumbs$.next(n)}clear(){this._breadcrumbs$.next([{titulo:``,urlNavegacao:`/`}])}static ɵfac=function(t){return new(t||e)};static ɵprov=ie$3({token:e,factory:e.ɵfac,providedIn:`root`})};function lge(e){e||(e=v(tt));let n=new Q$1(t=>{if(e.destroyed){t.next();return}return e.onDestroy(t.next.bind(t))});return t=>t.pipe(Qt$3(n))}function cge(e,n){let t=n?.injector??v(fe$3),r=new ca$2(1),i=sr$2(()=>{let o;try{o=e()}catch(s){oe$1(()=>r.error(s));return}oe$1(()=>r.next(o))},{injector:t,manualCleanup:!0});return t.get(tt).onDestroy(()=>{i.destroy(),r.complete()}),r.asObservable()}var fge={production:!0,api_url:`https://hellsgate.tjmt.jus.br/jurisprudencia`,api_administrativo_url:`https://hellsgate.tjmt.jus.br/jurisprudencia-administrativo`,api_url_site:`https://old.tjmt.jus.br/webapi/api/`,consulta_publica_cia:`https://consultaadministrativa.tjmt.jus.br?numero=`,consulta_publica_processo:`https://consultaprocessual.tjmt.jus.br/consulta-retorno/`};function qR(e){return Error(`Unable to find icon with the name "${e}"`)}function fq(){return Error(`Could not find HttpClient for use with Angular Material icons. Please add provideHttpClient() to your providers.`)}function YR(e){return Error(`The URL provided to MatIconRegistry was not trusted as a resource URL via Angular's DomSanitizer. Attempted URL was "${e}".`)}function KR(e){return Error(`The literal provided to MatIconRegistry was not trusted as safe HTML by Angular's DomSanitizer. Attempted literal was "${e}".`)}var ao$1=class{url;svgText;options;svgElement=null;constructor(n,t,r){this.url=n,this.svgText=t,this.options=r}};var XR=(()=>{class e{_httpClient;_sanitizer;_errorHandler;_document;_svgIconConfigs=/* @__PURE__ */ new Map;_iconSetConfigs=/* @__PURE__ */ new Map;_cachedIconsByUrl=/* @__PURE__ */ new Map;_inProgressUrlFetches=/* @__PURE__ */ new Map;_fontCssClassesByAlias=/* @__PURE__ */ new Map;_resolvers=[];_defaultFontSetClass;constructor(t,r,i,o){this._httpClient=t,this._sanitizer=r,this._errorHandler=o,this._document=i}addSvgIcon(t,r,i){return this.addSvgIconInNamespace(``,t,r,i)}addSvgIconLiteral(t,r,i){return this.addSvgIconLiteralInNamespace(``,t,r,i)}addSvgIconInNamespace(t,r,i,o){return this._addSvgIconConfig(t,r,new ao$1(i,null,o))}addSvgIconResolver(t){return this._resolvers.push(t),this}addSvgIconLiteralInNamespace(t,r,i,o){let s=this._sanitizer.sanitize(Ve.HTML,i);if(!s)throw KR(i);let c=za$2(s);return this._addSvgIconConfig(t,r,new ao$1(``,c,o))}addSvgIconSet(t,r){return this.addSvgIconSetInNamespace(``,t,r)}addSvgIconSetLiteral(t,r){return this.addSvgIconSetLiteralInNamespace(``,t,r)}addSvgIconSetInNamespace(t,r,i){return this._addSvgIconSetConfig(t,new ao$1(r,null,i))}addSvgIconSetLiteralInNamespace(t,r,i){let o=this._sanitizer.sanitize(Ve.HTML,r);if(!o)throw KR(r);let s=za$2(o);return this._addSvgIconSetConfig(t,new ao$1(``,s,i))}registerFontClassAlias(t,r=t){return this._fontCssClassesByAlias.set(t,r),this}classNameForFontAlias(t){return this._fontCssClassesByAlias.get(t)||t}setDefaultFontSetClass(...t){return this._defaultFontSetClass=t,this}getDefaultFontSetClass(){return this._defaultFontSetClass??=pq(this._document),this._defaultFontSetClass}getSvgIconFromUrl(t){let r=this._sanitizer.sanitize(Ve.RESOURCE_URL,t);if(!r)throw YR(t);let i=this._cachedIconsByUrl.get(r);return i?J$1(Rh$1(i)):this._loadSvgIconFromConfig(new ao$1(t,null)).pipe(zt(o=>this._cachedIconsByUrl.set(r,o)),ue$2(o=>Rh$1(o)))}getNamedSvgIcon(t,r=``){let i=ZR(r,t),o=this._svgIconConfigs.get(i);if(o)return this._getSvgFromConfig(o);if(o=this._getIconConfigFromResolvers(r,t),o)return this._svgIconConfigs.set(i,o),this._getSvgFromConfig(o);let s=this._iconSetConfigs.get(r);return s?this._getSvgFromIconSetConfigs(t,s):fc(qR(i))}ngOnDestroy(){this._resolvers=[],this._svgIconConfigs.clear(),this._iconSetConfigs.clear(),this._cachedIconsByUrl.clear()}_getSvgFromConfig(t){return t.svgText?J$1(Rh$1(this._svgElementFromConfig(t))):this._loadSvgIconFromConfig(t).pipe(ue$2(r=>Rh$1(r)))}_getSvgFromIconSetConfigs(t,r){let i=this._extractIconWithNameFromAnySet(t,r);if(i)return J$1(i);return hc(r.filter(s=>!s.svgText).map(s=>this._loadSvgIconSetFromConfig(s).pipe(Hi$1(c=>{let f=`Loading icon set URL: ${this._sanitizer.sanitize(Ve.RESOURCE_URL,s.url)} failed: ${c.message}`;return this._errorHandler.handleError(new Error(f)),J$1(null)})))).pipe(ue$2(()=>{let s=this._extractIconWithNameFromAnySet(t,r);if(!s)throw qR(t);return s}))}_extractIconWithNameFromAnySet(t,r){for(let i=r.length-1;i>=0;i--){let o=r[i];if(o.svgText&&o.svgText.toString().indexOf(t)>-1){let s=this._svgElementFromConfig(o),c=this._extractSvgIconFromSet(s,t,o.options);if(c)return c}}return null}_loadSvgIconFromConfig(t){return