window.WalsegIngestLane = {
  name: "WalsegIngestLane",
  props: { volumes: Array, selectedVol: String, lastJob: Object },
  emits: ["ingested"],
  data() { return { sourceName: "", strictCrc: true, busy: false, message: "" }; },
  methods: {
    async submit(ev) {
      const file = this.$refs.file.files[0];
      if (!file) { this.message = "请选择段文件"; return; }
      const fd = new FormData();
      fd.append("vol_key", this.selectedVol);
      fd.append("source_name", this.sourceName || file.name);
      fd.append("strict_crc", this.strictCrc ? "true" : "false");
      fd.append("file", file);
      this.busy = true;
      this.message = "";
      try {
        const res = await fetch("/api/ingest/upload", { method: "POST", body: fd, credentials: "include" });
        const data = await res.json();
        if (!data.ok) { this.message = data.message || "投喂失败"; return; }
        this.message = "作业 " + data.outcome.job_key + " 完成";
        this.$emit("ingested", data.outcome);
      } finally { this.busy = false; }
    }
  },
  template: `
  <section class="panel">
    <h2>字节投喂</h2>
    <p class="muted">仅接受页长整数倍的原始段；CRC 严检开启时畸形页进入隔离廊。</p>
    <div class="form-row">
      <label>源名<input v-model="sourceName" placeholder="如 seg-demo-a"/></label>
      <label>严检 CRC<input type="checkbox" v-model="strictCrc"/></label>
      <label>段文件<input type="file" ref="file"/></label>
      <button class="btn" :disabled="busy" @click="submit">开始投喂</button>
    </div>
    <p v-if="message" class="muted">{{ message }}</p>
    <div v-if="lastJob" class="muted">
      最近：{{ lastJob.job_key }} · 好页 {{ lastJob.good_pages }} / 坏页 {{ lastJob.bad_pages }}
      · 窗内入卷 {{ lastJob.window_accepted }} · 窗外拒止 {{ lastJob.window_rejected }}
      · 累计拒止 {{ lastJob.reject_total }}
      <span :class="lastJob.formal_pages_unchanged ? 'tag-warn' : 'tag-ok'">
        {{ lastJob.formal_pages_unchanged ? '窗内正式段零增零改' : '窗内正式段已推进' }}
      </span>
    </div>
    <ul class="muted" style="margin-top:10px;padding-left:18px">
      <li>段文件须为 512 字节整数倍，否则上传直接被拒。</li>
      <li>严检 CRC 开启时单页校验失败会记入隔离廊。</li>
      <li>页头序号跌出解码有效窗的过期页当场无状态丢弃，只记拒止，不覆盖窗内正式行。</li>
      <li>配额按窗内入卷页数递增，越窗旧页不占配额。</li>
    </ul>
  </section>`
};
