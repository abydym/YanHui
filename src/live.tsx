import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  FilePenLine,
  Inbox,
  LockKeyhole,
  LogOut,
  Menu,
  RefreshCw,
  Search,
  Send,
  Settings,
  Star,
  X,
} from "lucide-react";
import { Compose, fresh, type Draft } from "./Compose";
import { brand } from "./brand";
import { Mark } from "./Scenery";
import { defaults, modes, themes, variables, type Appearance } from "./theme";
import "./style.css";
import "./live.css";

type Header = {
  id: string;
  name: string;
  to: string;
  title: string;
  time: string;
  unread: boolean;
  star: boolean;
  size: number;
};
type Page = {
  compose?: boolean;
  items: Header[];
  total: number;
  page: number;
  pages: number;
};
type Body = {
  replyTo?: string;
  reference?: string;
  editable?: boolean;
  text: string;
  clipped: boolean;
  other: number;
  html: boolean;
};
type Box = "inbox" | "sent" | "drafts";
const boxes = [
  ["inbox", "收件箱", Inbox],
  ["sent", "已发送", Send],
  ["drafts", "草稿箱", FilePenLine],
] as const;
const empty: Page = { items: [], total: 0, page: 0, pages: 1 };
const system = matchMedia("(prefers-color-scheme: dark)");
const demo = import.meta.env.MODE === "demo";
const webmail = import.meta.env.VITE_WEBMAIL_URL;
const messages: Record<string, string> = {
  identity: "邮件位置已变化，请刷新列表。",
  large: "正文超过安全读取上限。",
  format: "该邮件格式暂不支持。",
  folder: "服务器未返回此文件夹。",
  busy: "上一请求尚未结束，请稍后重试。",
  connection: "连接暂时不可用，请重试或刷新页面。",
};
async function api<T>(data: object): Promise<T> {
  if (import.meta.env.MODE === "demo")
    return (await import("./demo")).respond(data) as T;
  const headers = { "Content-Type": "application/json", "X-YanHui": "web" };
  const res = await fetch("/yanhui/api", {
    method: "POST",
    cache: "no-store",
    headers,
    body: JSON.stringify(data),
    signal: AbortSignal.timeout(46000),
    redirect: "manual",
  });
  if (res.type === "opaqueredirect" || res.status === 401) {
    if (!["send", "save"].includes((data as { op: string }).op))
      location.replace("/yanhui/");
    throw Error("connection");
  }
  if (!res.ok) throw Error("connection");
  const value = await res.json();
  if (value.error) throw Error(value.error);
  return value;
}
function App() {
  const [pref, style] = useState<Appearance>(() => {
    try {
      const p = JSON.parse(
        localStorage.getItem("yanhui.appearance.v1") || "null",
      );
      if (
        p &&
        Object.hasOwn(modes, p.mode) &&
        themes.some((t) => t.id === p.theme)
      )
        return p;
    } catch {}
    return defaults;
  });
  useEffect(() => {
    try {
      localStorage.setItem("yanhui.appearance.v1", JSON.stringify(pref));
    } catch {}
  }, [pref]);
  const [dark, night] = useState(system.matches);
  const [box, setBox] = useState<Box>("inbox");
  const [page, setPage] = useState(empty);
  const [current, select] = useState<Header>();
  const [body, show] = useState<Body>();
  const [wait, busy] = useState(false);
  const [error, warn] = useState("");
  const [query, search] = useState("");
  const [filter, change] = useState("全部");
  const [drawer, menu] = useState(false);
  const [editor, edit] = useState<Draft>();
  const [notice, notify] = useState("");
  const [ended, finish] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const lock = useRef(false);
  const rows = page.items.filter(
    (m) =>
      (filter === "全部" || (filter === "未读" ? m.unread : m.star)) &&
      query
        .trim()
        .toLowerCase()
        .split(/\s+/)
        .every((t) =>
          [m.title, m.to, m.name].join(" ").toLowerCase().includes(t),
        ),
  );
  function back() {
    select(undefined);
    show(undefined);
    warn("");
  }
  async function load(fn: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    busy(true);
    warn("");
    try {
      await fn();
    } catch (e) {
      warn(messages[(e as Error).message] || messages.connection);
    } finally {
      lock.current = false;
      busy(false);
    }
  }
  function list(next: Box, n = 0) {
    void load(async () => {
      back();
      menu(false);
      setBox(next);
      search("");
      change("全部");
      setPage({ ...empty, page: n });
      setPage(await api<Page>({ op: "list", box: next, page: n }));
    });
  }
  function read(m: Header) {
    void load(async () => {
      select(m);
      show(undefined);
      show(await api<Body>({ op: "read", box, id: m.id }));
    });
  }
  function exit() {
    back();
    setPage(empty);
    search("");
    finish(true);
    if (!demo) location.replace("/cdn-cgi/access/logout");
  }
  useEffect(() => {
    const fn = () => night(system.matches);
    system.addEventListener("change", fn);
    const restore = (e: PageTransitionEvent) => {
      if (e.persisted) location.reload();
    };
    window.addEventListener("pageshow", restore);
    list("inbox");
    return () => {
      system.removeEventListener("change", fn);
      window.removeEventListener("pageshow", restore);
    };
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (
        e.ctrlKey ||
        e.altKey ||
        e.metaKey ||
        dialog.current?.open ||
        editor ||
        e.isComposing ||
        wait ||
        ended
      )
        return;
      if (e.key === "Escape") {
        menu(false);
        back();
        input.current?.blur();
        return;
      }
      if (e.target === input.current || drawer) return;
      if (e.key === "/") {
        e.preventDefault();
        back();
        requestAnimationFrame(() => input.current?.focus());
      }
      if (e.key === "j" || e.key === "k") {
        const next =
          rows[current ? rows.indexOf(current) + (e.key === "j" ? 1 : -1) : 0];
        if (next) read(next);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  useEffect(() => {
    document.querySelector(".chosen")?.scrollIntoView({ block: "nearest" });
  }, [current]);
  const title = boxes.find((b) => b[0] === box)![1];
  const status = wait
    ? brand.loading
    : error ||
      (!rows.length
        ? query || filter !== "全部"
          ? brand.noResults
          : box === "inbox"
            ? brand.empty
            : "此文件夹为空。"
        : brand.idle);
  const retry = (
    <button
      className="outline"
      disabled={wait}
      onClick={() => (current ? read(current) : list(box, page.page))}
    >
      <RefreshCw />
      重新读取
    </button>
  );
  return (
    <div style={variables(pref, dark)} className="app live">
      {ended ? (
        <div className="idle">
          <Mark />
          已退出雁回，可关闭此页面。
        </div>
      ) : (
        <div
          className={
            "layout" + (drawer ? " drawer" : "") + (current ? " reading" : "")
          }
        >
          {drawer && (
            <button
              className="scrim"
              aria-label="关闭导航"
              onClick={() => menu(false)}
            />
          )}
          <aside>
            <div className="brand">
              <Mark />
              {brand.name}
              <button
                className="mobile push"
                aria-label="收起菜单"
                onClick={() => menu(false)}
              >
                <X />
              </button>
            </div>
            <div className="line secure">
              <LockKeyhole />
              {demo ? "示例信件" : page.compose ? "个人邮箱" : "只读邮箱"}
            </div>
            {page.compose && (
              <button
                className="primary"
                onClick={() => {
                  menu(false);
                  edit(fresh());
                }}
              >
                <FilePenLine />
                写信
              </button>
            )}
            {!demo && webmail && (
              <button
                className="primary"
                style={{ marginTop: 12 }}
                onClick={() => location.assign(webmail)}
              >
                <FilePenLine />
                原邮箱
              </button>
            )}
            <nav>
              {boxes.map(([id, name, Image]) => (
                <button
                  key={id}
                  disabled={wait}
                  aria-current={box === id ? "page" : undefined}
                  onClick={() => list(id)}
                >
                  <Image />
                  {name}
                </button>
              ))}
            </nav>
            <footer>
              <button
                onClick={() => {
                  menu(false);
                  dialog.current?.showModal();
                }}
              >
                <Settings />
                设置与外观
              </button>
              <button onClick={exit}>
                <LogOut />
                退出雁回
              </button>
              <small>{brand.motto}</small>
            </footer>
          </aside>
          <main>
            <header>
              <div className="bar">
                <button
                  className="mobile"
                  aria-label="菜单"
                  onClick={() => menu(true)}
                >
                  <Menu />
                </button>
                <h1>{title}</h1>
                <small>{page.total} 封</small>
                {page.compose && (
                  <button
                    className="mobile"
                    aria-label="写信"
                    onClick={() => edit(fresh())}
                  >
                    <FilePenLine />
                  </button>
                )}
                <button
                  className="push"
                  aria-label="刷新列表"
                  disabled={wait}
                  onClick={() => list(box)}
                >
                  <RefreshCw className={wait ? "spin" : ""} />
                </button>
              </div>
              <label className="find line">
                <Search />
                <input
                  ref={input}
                  type="search"
                  disabled={wait}
                  aria-label="搜索本页"
                  placeholder="在本页搜索联系人、主题"
                  value={query}
                  onChange={(e) => {
                    search(e.target.value);
                    back();
                  }}
                />
                <kbd>/</kbd>
              </label>
              <div className="line filters">
                {["全部", "未读", "星标"].map((f) => (
                  <button
                    key={f}
                    disabled={wait}
                    aria-pressed={filter === f}
                    onClick={() => {
                      change(f);
                      back();
                    }}
                  >
                    {f}
                  </button>
                ))}
              </div>
            </header>
            <div className="list" key={box + page.page}>
              {!rows.length && (
                <div className="empty" role="status">
                  {status}
                  {error && retry}
                </div>
              )}
              {rows.map((m) => (
                <button
                  key={m.id}
                  disabled={wait}
                  className={
                    "row" +
                    (m.unread ? " unread" : "") +
                    (current === m ? " chosen" : "")
                  }
                  onClick={() => read(m)}
                >
                  <div className="line">
                    <strong>{m.name}</strong>
                    <time className="push">{m.time.slice(5)}</time>
                    {m.star && <Star className="gold" />}
                  </div>
                  <div className="subject">{m.title}</div>
                  <div className="preview">{m.to}</div>
                </button>
              ))}
            </div>
            <div className="line pages">
              <button
                aria-label="上一页"
                disabled={wait || page.page < 1}
                onClick={() => list(box, page.page - 1)}
              >
                <ChevronLeft />
              </button>
              <small>
                {page.page + 1} / {page.pages}
              </small>
              <button
                aria-label="下一页"
                disabled={wait || page.page >= page.pages - 1}
                onClick={() => list(box, page.page + 1)}
              >
                <ChevronRight />
              </button>
            </div>
          </main>
          {current ? (
            <article key={current.id}>
              <div className="bar tools">
                <button aria-label="返回列表" onClick={back}>
                  <ArrowLeft />
                </button>
                <small>{title}</small>
                <small className="push">
                  {Math.ceil(current.size / 1024)} KB
                </small>
              </div>
              <section>
                <h2>{current.title}</h2>
                <div className="line who">
                  <span className="avatar">{current.name.slice(0, 1)}</span>
                  <div>
                    <strong>{current.name}</strong>
                    <small>
                      {box === "inbox" ? "来自" : "发往"} {current.to}
                    </small>
                  </div>
                  <time>{current.time}</time>
                </div>
                {!body ? (
                  <div role="status" className="empty">
                    {status}
                    {error && retry}
                  </div>
                ) : (
                  <>
                    <div className="copy">
                      {body.text || "没有可预览的文字正文。"}
                    </div>
                    <div className="info">
                      {body.clipped && <p>正文过长，仅展示开头部分。</p>}
                      {body.other > 0 && (
                        <p>另有 {body.other} 个附件或内嵌部分，未下载。</p>
                      )}
                      {body.html && <p>HTML 已转为纯文本，未加载外部图片。</p>}
                      <small>阅读时保留原邮件状态</small>
                      {box === "inbox" && page.compose && (
                        <button
                          className="outline"
                          onClick={() =>
                            edit({
                              ...fresh(),
                              to: body.replyTo ?? current.to,
                              subject:
                                "Re: " + current.title.replace(/^re:\s*/i, ""),
                              reply: body.reference,
                            })
                          }
                        >
                          回复
                        </button>
                      )}
                      {box === "drafts" &&
                        page.compose &&
                        (body.editable ? (
                          <button
                            className="outline"
                            disabled={wait}
                            onClick={() =>
                              load(async () => {
                                const draft = await api<Draft>({
                                  op: "edit",
                                  box,
                                  id: current.id,
                                });
                                if (!draft) throw Error("identity");
                                edit({ ...draft, draft: current.id });
                              })
                            }
                          >
                            续写草稿
                          </button>
                        ) : (
                          <p>其他客户端的草稿请在原邮箱继续编辑。</p>
                        ))}
                    </div>
                  </>
                )}
              </section>
            </article>
          ) : (
            <article className="idle">
              <Mark size={66} />
              <h2>{status}</h2>
              <small>{brand.motto}</small>
            </article>
          )}
          {editor && (
            <Compose
              initial={editor}
              api={api}
              done={(folder, msg) => {
                edit(undefined);
                if (msg) notify(msg);
                if (folder) list(folder);
              }}
            />
          )}
          {notice && (
            <button className="toast" role="status" onClick={() => notify("")}>
              {notice} ×
            </button>
          )}
          <dialog ref={dialog}>
            <div className="line">
              <strong>设置与外观</strong>
              <button
                className="push"
                aria-label="关闭"
                onClick={() => dialog.current?.close()}
              >
                <X />
              </button>
            </div>
            <label className="setting">
              主题
              <select
                value={pref.theme}
                onChange={(e) => style({ ...pref, theme: e.target.value })}
              >
                {themes.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </label>
            <div className="setting">
              外观
              <div className="line">
                {(Object.keys(modes) as Array<Appearance["mode"]>).map((m) => (
                  <button
                    aria-pressed={pref.mode === m}
                    key={m}
                    onClick={() => style({ ...pref, mode: m })}
                  >
                    {modes[m]}
                  </button>
                ))}
              </div>
            </div>
            <p className="muted">
              打开邮件时保留未读状态。搜索和筛选只作用于本页。可用 J、K
              切换邮件，按 / 搜索，Esc 返回。草稿需手动保存。
            </p>
          </dialog>
        </div>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
