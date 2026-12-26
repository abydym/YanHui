import { useEffect, useRef, useState } from "react";
import { Paperclip, Send, X, Feather } from "lucide-react";
import { brand } from "./brand";
import "./compose.css";

export type Attachment = { name: string; data: string };
export type Draft = {
  to: string;
  subject: string;
  text: string;
  files: Attachment[];
  draft?: string;
  reply?: string;
};
export function fresh(): Draft {
  return { to: "", subject: "", text: "", files: [] };
}
export type Request = <T>(data: object) => Promise<T>;
type Props = {
  initial: Draft;
  api: Request;
  done: (folder?: "sent" | "drafts", notice?: string) => void;
};
const demo = import.meta.env.MODE === "demo";
function encode(file: File) {
  return new Promise<Attachment>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = reject;
    reader.onload = () =>
      resolve({ name: file.name, data: String(reader.result).split(",")[1] });
    reader.readAsDataURL(file);
  });
}
export function Compose({ initial, api, done }: Props) {
  const [d, set] = useState(initial),
    [busy, wait] = useState(false),
    [error, warn] = useState(""),
    [confirm, review] = useState(false);
  const [uncertain, freeze] = useState(false);
  const ref = useRef<HTMLDialogElement>(null),
    pick = useRef<HTMLInputElement>(null);
  const nonce = useRef(crypto.randomUUID());
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  useEffect(() => {
    function guard(e: BeforeUnloadEvent) {
      if (d !== initial || busy) {
        e.preventDefault();
        e.returnValue = true;
      }
    }
    window.addEventListener("beforeunload", guard);
    return () => window.removeEventListener("beforeunload", guard);
  }, [busy, d, initial]);
  function update(p: Partial<Draft>) {
    set({ ...d, ...p });
    warn("");
    review(false);
  }
  function cancel() {
    if (
      !busy &&
      (d === initial ||
        window.confirm("离开会丢弃尚未保存的修改，确定关闭吗？"))
    )
      done();
  }
  async function attach(files: File[]) {
    if (!files.length) return;
    if (
      files.length + d.files.length > 5 ||
      files.reduce((s, f) => s + f.size, 0) +
        d.files.reduce((s, f) => s + atob(f.data).length, 0) >
        2097152
    ) {
      warn("最多 5 个文件，合计 2 MiB。");
      return;
    }
    wait(true);
    try {
      update({
        files: [...d.files, ...(await Promise.all(files.map(encode)))],
      });
    } catch {
      warn("读取文件失败，请重新选择。");
    } finally {
      wait(false);
    }
  }
  async function submit(op: "send" | "save") {
    if (busy || uncertain) return;
    if (
      op === "send" &&
      (!d.to.trim() || !d.subject.trim() || (!d.text.trim() && !d.files.length))
    ) {
      warn("请填写收件人、主题和正文或附件。");
      return;
    }
    if (op === "send" && !confirm) {
      review(true);
      warn("");
      return;
    }
    wait(true);
    warn("");
    try {
      const result = await api<{ state: string; retained?: boolean }>({
        ...d,
        to: d.to.trim(),
        op,
        confirmed: op === "send",
        nonce: nonce.current,
      });
      const { state } = result;
      if (state === "rejected") {
        nonce.current = crypto.randomUUID();
        review(false);
        warn("发件服务拒绝了本次请求，请核对收件人和发件配置。");
        return;
      }
      if (state === "accepted") {
        done("sent", "发件服务已接受，已发送副本未确认，请勿重发。");
        return;
      }
      if (state !== "sent" && state !== "saved") throw Error("uncertain");
      done(
        op === "send" ? "sent" : "drafts",
        (demo ? "演示 · " : "") +
          (op === "send" ? brand.sent : "草稿已保存。") +
          (result.retained ? " 旧草稿仍保留，请核对。" : ""),
      );
    } catch (e) {
      const reason = (e as Error).message;
      if (
        [
          "invalid",
          "address",
          "identity",
          "folder",
          "disabled",
          "busy",
          "connection-before",
        ].includes(reason)
      ) {
        review(false);
        warn(
          reason === "identity"
            ? "草稿已变更，请复制内容后重新打开。"
            : reason === "address"
              ? "请填写一个完整的邮箱地址。"
              : "请核对内容、附件、文件夹及邮箱配置。",
        );
      } else {
        freeze(true);
        review(false);
        warn("结果尚未确认，请核对邮箱，避免重复提交。可先复制正文。");
      }
    } finally {
      wait(false);
    }
  }
  return (
    <dialog
      className="compose"
      ref={ref}
      onCancel={(e) => {
        e.preventDefault();
        cancel();
      }}
    >
      <div className="line">
        <Feather />
        <strong>{d.draft ? "续写草稿" : d.reply ? "回信" : "写信"}</strong>
        <button
          aria-label="关闭写信"
          className="push"
          disabled={busy}
          onClick={cancel}
        >
          <X />
        </button>
      </div>
      <fieldset disabled={busy || confirm || uncertain}>
        <input
          type="email"
          value={d.to}
          aria-label="收件人"
          placeholder="收件人 · 一个邮箱地址"
          maxLength={254}
          onChange={(e) => update({ to: e.target.value })}
        />
        <input
          value={d.subject}
          placeholder="主题"
          aria-label="主题"
          maxLength={250}
          onChange={(e) => update({ subject: e.target.value })}
        />
        <textarea
          aria-label="正文"
          placeholder="见字如晤。"
          value={d.text}
          maxLength={100000}
          onChange={(e) => update({ text: e.target.value })}
        />
        <input
          hidden
          type="file"
          multiple
          ref={pick}
          onChange={(e) => {
            void attach(Array.from(e.target.files || []));
            e.target.value = "";
          }}
        />
        <button onClick={() => pick.current?.click()}>
          <Paperclip />
          添加附件 <small>合计 2 MiB</small>
        </button>
        {d.files.map((file, i) => (
          <button
            key={i}
            onClick={() => update({ files: d.files.filter((_, n) => n !== i) })}
          >
            {file.name}
            <X />
          </button>
        ))}
      </fieldset>
      {confirm && (
        <p className="note">
          将发送给 <b>{d.to}</b>，共 {d.files.length} 个附件。
          {demo ? "演示不会对外发信。" : ""}
        </p>
      )}
      <p role="status" className="muted">
        {busy
          ? "正在处理，请稍候…"
          : error ||
            (demo ? "本地演示 · 仅本次页面有效" : "手动保存至服务器草稿箱")}
      </p>
      <div className="line bottom">
        {confirm ? (
          <button
            className="push"
            disabled={busy}
            onClick={() => review(false)}
          >
            返回编辑
          </button>
        ) : (
          <button
            className="outline push"
            disabled={busy || uncertain}
            onClick={() => submit("save")}
          >
            保存草稿
          </button>
        )}
        <button
          disabled={busy || uncertain}
          className="primary"
          onClick={() => submit("send")}
        >
          <Send />
          {confirm ? "确认发送" : "发送"}
        </button>
      </div>
    </dialog>
  );
}
