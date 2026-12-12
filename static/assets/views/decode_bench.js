window.WalsegDecodeBench = {
  name: "WalsegDecodeBench",
  props: { faults: Array, volumes: Array, selectedVol: String },
  data() { return { pages: [], window: null, busy: false }; },
  methods: {
    async preview() {
      const file = this.$refs.sample.files[0];
      if (!file) return;
      const fd = new FormData();
      fd.append("file", file);
      if (this.selectedVol) fd.append("vol_key", this.selectedVol);
      this.busy = true;
      try {
        const res = await fetch("/api/decode/preview", { method: "POST", body: fd, credentials: "include" });
        const data = await res.json();
        this.pages = data.pages || [];
        this.window = data.window || null;
      } finally { this.busy = false; }
    },
    verdictClass(p) {
      if (!p.ok) return "tag-bad";
      return p.overwrite_allowed ? "tag-ok" : "tag-warn";
    },
    verdictLabel(p) {
      if (!p.ok) return p.error_code || "拒页";
      if (p.overwrite_allowed) return "窗内新页 · 可入卷";
      return "窗外/重复 · 禁覆（甲：无状态丢弃）";
    },
  },
  template: `
  <section class="panel">
    <h2>解码预览与页型故障表</h2>
    <div class="form-row">
      <label>对照段卷
        <select :value="selectedVol" disabled>
          <option v-if="selectedVol">{{ selectedVol }}</option>
        </select>
      </label>
      <label>样本页文件<input type="file" ref="sample"/></label>
      <button class="btn" :disabled="busy" @click="preview">扫页预览</button>
    </div>
    <p class="muted" v-if="window">
      解码有效窗 [{{ window.floor_lsn }}, {{ window.head_lsn }}] · 处置口径 {{ window.policy }}
    </p>
    <div class="grid-two">
      <div>
        <h3 class="muted">扫页结果</h3>
        <div v-for="p in pages" :key="p.index" :class="verdictClass(p)" style="margin-bottom:8px">
          <span :class="verdictClass(p)">#{{ p.index }}</span>
          <span v-if="p.ok"> LSN {{ p.lsn }} · 记录 {{ p.records.length }} · {{ verdictLabel(p) }}</span>
          <span v-else> {{ p.error_code }} · 禁覆</span>
        </div>
      </div>
      <div>
        <h3 class="muted">登记故障表</h3>
        <div class="fault-grid">
          <div v-for="f in faults" :key="f.slug" class="fault-card">
            <strong>{{ f.cut_id }}. {{ f.title }}</strong><br/>
            <span class="muted">页型 0x{{ f.page_type.toString(16) }} · {{ f.wired ? '已接' : '空桩' }}</span>
          </div>
        </div>
      </div>
    </div>
    <p class="muted">扫页预览不上账，仅供值班对照 TLV 偏移与错误码。</p>
    <p class="muted">窗口灯只对窗内新页显示可覆盖齐套态；页头序号越窗的旧页一律标禁覆。</p>
    <p class="muted">页型故障表通过页型登记表发现，与 ribwave 文件名扫描机制不同。</p>
  </section>`
};
