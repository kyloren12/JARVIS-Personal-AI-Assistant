import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  BrainCircuit, FileText, MessageSquare, Pencil, Plus, RefreshCw, Search, Sparkles, StickyNote,
  Trash2, TriangleAlert, User, X,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { api, errorMessage, formatDateTime, formatRelative, titleCase } from '../api';
import type { Memory, Note } from '../types';
import {
  Badge, ConfirmDialog, EmptyState, Field, Modal, Panel, SectionHeading, Spinner, StatusDot,
} from '../components/ui';

type Tab = 'conversations' | 'memories' | 'notes';
const MEMORY_KINDS = ['fact', 'preference', 'note', 'project', 'context', 'task'];

export default function MemoryPage() {
  const {
    conversations, activeConversation, refreshConversations, openConversation, deleteConversation, newConversation,
    pushToast, settings,
  } = useApp();
  const navigate = useNavigate();
  const [tab, setTab] = useState<Tab>('conversations');

  // conversations
  const [convSearch, setConvSearch] = useState('');
  const [convLoading, setConvLoading] = useState(false);
  const [deleteConvTarget, setDeleteConvTarget] = useState<string | null>(null);
  const [deleteConvBusy, setDeleteConvBusy] = useState(false);

  // memories
  const [memories, setMemories] = useState<Memory[]>([]);
  const [memLoading, setMemLoading] = useState(false);
  const [memError, setMemError] = useState<string | null>(null);
  const [memQ, setMemQ] = useState('');
  const [memKind, setMemKind] = useState('');
  const [memModalOpen, setMemModalOpen] = useState(false);
  const [memEditing, setMemEditing] = useState<Memory | null>(null);
  const [memContent, setMemContent] = useState('');
  const [memDraftKind, setMemDraftKind] = useState('fact');
  const [memTags, setMemTags] = useState('');
  const [memSaving, setMemSaving] = useState(false);
  const [deleteMemTarget, setDeleteMemTarget] = useState<Memory | null>(null);
  const [extracting, setExtracting] = useState(false);

  // notes
  const [notes, setNotes] = useState<Note[]>([]);
  const [notesLoading, setNotesLoading] = useState(false);
  const [notesError, setNotesError] = useState<string | null>(null);
  const [noteQ, setNoteQ] = useState('');
  const [noteModalOpen, setNoteModalOpen] = useState(false);
  const [noteEditing, setNoteEditing] = useState<Note | null>(null);
  const [noteTitle, setNoteTitle] = useState('');
  const [noteContent, setNoteContent] = useState('');
  const [noteSaving, setNoteSaving] = useState(false);
  const [deleteNoteTarget, setDeleteNoteTarget] = useState<Note | null>(null);

  const loadMemories = useCallback(async (q = '', kind = '') => {
    setMemLoading(true); setMemError(null);
    try {
      const params = new URLSearchParams();
      if (q.trim()) params.set('q', q.trim());
      if (kind) params.set('kind', kind);
      const res = await api<{ items: Memory[] }>(`/api/memories${params.toString() ? `?${params}` : ''}`);
      setMemories(res.items);
    } catch (err) {
      setMemError(errorMessage(err));
    } finally {
      setMemLoading(false);
    }
  }, []);

  const loadNotes = useCallback(async (q = '') => {
    setNotesLoading(true); setNotesError(null);
    try {
      const params = new URLSearchParams();
      if (q.trim()) params.set('q', q.trim());
      const res = await api<{ items: Note[] }>(`/api/notes${params.toString() ? `?${params}` : ''}`);
      setNotes(res.items);
    } catch (err) {
      setNotesError(errorMessage(err));
    } finally {
      setNotesLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshConversations();
    void loadMemories();
    void loadNotes();
  }, [loadMemories, loadNotes, refreshConversations]);

  useEffect(() => {
    const id = window.setTimeout(() => { void loadMemories(memQ, memKind); }, 250);
    return () => window.clearTimeout(id);
  }, [loadMemories, memKind, memQ]);

  useEffect(() => {
    const id = window.setTimeout(() => { void loadNotes(noteQ); }, 250);
    return () => window.clearTimeout(id);
  }, [loadNotes, noteQ]);

  const filteredConversations = useMemo(() => {
    const q = convSearch.trim().toLowerCase();
    if (!q) return conversations;
    return conversations.filter((c) => c.title.toLowerCase().includes(q) || c.id.toLowerCase().includes(q));
  }, [convSearch, conversations]);

  const refreshAll = async () => {
    setConvLoading(true);
    await Promise.all([refreshConversations(), loadMemories(memQ, memKind), loadNotes(noteQ)]);
    setConvLoading(false);
  };

  // conversation actions
  const selectConversation = async (id: string) => {
    await openConversation(id);
  };
  const startNewConversation = () => {
    newConversation();
    navigate('/');
  };
  const confirmDeleteConversation = async () => {
    if (!deleteConvTarget) return;
    setDeleteConvBusy(true);
    try {
      await deleteConversation(deleteConvTarget);
      pushToast('Conversation deleted', 'info');
      setDeleteConvTarget(null);
    } catch { /* toast handled in context */ } finally {
      setDeleteConvBusy(false);
    }
  };

  // memory actions
  const openAddMemory = () => {
    setMemEditing(null); setMemContent(''); setMemDraftKind('fact'); setMemTags(''); setMemModalOpen(true);
  };
  const openEditMemory = (m: Memory) => {
    setMemEditing(m); setMemContent(m.content); setMemDraftKind(m.kind || 'fact'); setMemTags((m.tags || []).join(', ')); setMemModalOpen(true);
  };
  const saveMemory = async (e: FormEvent) => {
    e.preventDefault();
    if (!memContent.trim()) return;
    setMemSaving(true);
    try {
      const payload = {
        content: memContent.trim(), kind: memDraftKind,
        tags: memTags.split(',').map((t) => t.trim()).filter(Boolean),
      };
      if (memEditing) await api(`/api/memories/${memEditing.id}`, { method: 'PUT', body: payload });
      else await api('/api/memories', { method: 'POST', body: payload });
      pushToast(memEditing ? 'Memory updated' : 'Memory saved', 'success');
      setMemModalOpen(false);
      await loadMemories(memQ, memKind);
    } catch (err) {
      pushToast('Could not save memory', 'error', errorMessage(err));
    } finally {
      setMemSaving(false);
    }
  };
  const confirmDeleteMemory = async () => {
    if (!deleteMemTarget) return;
    try {
      await api(`/api/memories/${deleteMemTarget.id}`, { method: 'DELETE' });
      pushToast('Memory deleted', 'info');
      setDeleteMemTarget(null);
      await loadMemories(memQ, memKind);
    } catch (err) {
      pushToast('Could not delete memory', 'error', errorMessage(err));
    }
  };
  const extractMemories = async () => {
    setExtracting(true);
    try {
      const res = await api<{ created: Memory[]; message: string }>('/api/memories/extract', {
        method: 'POST', body: activeConversation?.id ? { conversation_id: activeConversation.id } : {},
      });
      pushToast('Memory extraction complete', res.created.length ? 'success' : 'info', res.message);
      await loadMemories(memQ, memKind);
    } catch (err) {
      pushToast('Extraction failed', 'error', errorMessage(err));
    } finally {
      setExtracting(false);
    }
  };

  // note actions
  const openAddNote = () => { setNoteEditing(null); setNoteTitle(''); setNoteContent(''); setNoteModalOpen(true); };
  const openEditNote = (n: Note) => { setNoteEditing(n); setNoteTitle(n.title); setNoteContent(n.content); setNoteModalOpen(true); };
  const saveNote = async (e: FormEvent) => {
    e.preventDefault();
    if (!noteTitle.trim() && !noteContent.trim()) return;
    setNoteSaving(true);
    try {
      const payload = { title: noteTitle.trim() || 'Untitled note', content: noteContent };
      if (noteEditing) await api(`/api/notes/${noteEditing.id}`, { method: 'PUT', body: payload });
      else await api('/api/notes', { method: 'POST', body: payload });
      pushToast(noteEditing ? 'Note updated' : 'Note created', 'success');
      setNoteModalOpen(false);
      await loadNotes(noteQ);
    } catch (err) {
      pushToast('Could not save note', 'error', errorMessage(err));
    } finally {
      setNoteSaving(false);
    }
  };
  const confirmDeleteNote = async () => {
    if (!deleteNoteTarget) return;
    try {
      await api(`/api/notes/${deleteNoteTarget.id}`, { method: 'DELETE' });
      pushToast('Note deleted', 'info');
      setDeleteNoteTarget(null);
      await loadNotes(noteQ);
    } catch (err) {
      pushToast('Could not delete note', 'error', errorMessage(err));
    }
  };

  const activeMessages = activeConversation?.messages || [];

  return (
    <div className="page">
      <SectionHeading
        eyebrow="Local Knowledge Vault"
        title="Memory"
        action={(
          <div className="inline-actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void extractMemories(); }} disabled={extracting}>
              {extracting ? <Spinner size={14} /> : <Sparkles size={14} />} Extract from conversation
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void refreshAll(); }} disabled={convLoading}>
              {convLoading ? <Spinner size={14} /> : <RefreshCw size={14} />} Refresh
            </button>
          </div>
        )}
      >
        Conversations, saved facts, preferences and notes live in a local SQLite database. Search, edit or delete anything. Private data stays on this computer unless you explicitly send it to a cloud AI provider.
      </SectionHeading>

      <div className="tabs" role="tablist" aria-label="Memory sections">
        <button type="button" role="tab" aria-selected={tab === 'conversations'} className={`tab ${tab === 'conversations' ? 'active' : ''}`} onClick={() => setTab('conversations')}>
          <MessageSquare size={16} /> Conversations <span className="tab-count">{conversations.length}</span>
        </button>
        <button type="button" role="tab" aria-selected={tab === 'memories'} className={`tab ${tab === 'memories' ? 'active' : ''}`} onClick={() => setTab('memories')}>
          <BrainCircuit size={16} /> Memories <span className="tab-count">{memories.length}</span>
        </button>
        <button type="button" role="tab" aria-selected={tab === 'notes'} className={`tab ${tab === 'notes' ? 'active' : ''}`} onClick={() => setTab('notes')}>
          <StickyNote size={16} /> Notes <span className="tab-count">{notes.length}</span>
        </button>
      </div>

      {tab === 'conversations' && (
        <div className="memory-conv-grid">
          <Panel
            eyebrow="History"
            title="Conversations"
            icon={<MessageSquare size={18} />}
            action={<button type="button" className="btn btn-primary btn-sm" onClick={startNewConversation}><Plus size={14} /> New chat</button>}
            bodyClass="tight"
          >
            <div className="search-box">
              <Search size={15} />
              <input className="input input-flat" placeholder="Search conversation titles…" value={convSearch} onChange={(e) => setConvSearch(e.target.value)} aria-label="Search conversations" />
            </div>
            <div className="conv-list">
              {filteredConversations.length === 0 && (
                <EmptyState icon={<MessageSquare size={22} />} title={conversations.length === 0 ? 'No conversations yet' : 'No matches'}>
                  {conversations.length === 0 ? 'Start a chat on the Command Center. Every exchange is stored locally.' : 'Try a different search term.'}
                </EmptyState>
              )}
              {filteredConversations.map((c) => (
                <div key={c.id} className={`conv-item ${activeConversation?.id === c.id ? 'active' : ''}`}>
                  <button type="button" className="conv-main" onClick={() => { void selectConversation(c.id); }}>
                    <span className="conv-title">{c.title || 'Untitled conversation'}</span>
                    <span className="conv-meta">{formatRelative(c.updated_at)} · {c.id.slice(0, 8)}</span>
                  </button>
                  <button type="button" className="icon-btn icon-btn-sm icon-btn-danger" onClick={() => setDeleteConvTarget(c.id)} aria-label={`Delete conversation ${c.title}`} title="Delete conversation">
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
            </div>
          </Panel>

          <Panel
            eyebrow="Transcript"
            title={activeConversation?.title || 'No conversation selected'}
            icon={<FileText size={18} />}
            action={activeConversation ? <Badge tone="cyan">{activeMessages.length} messages</Badge> : undefined}
            bodyClass="tight"
          >
            {!activeConversation ? (
              <EmptyState
                icon={<MessageSquare size={24} />} title="Select a conversation"
                action={<Link to="/" className="btn btn-primary btn-sm">Go to Command Center</Link>}
              >
                Choose a conversation on the left to read its full transcript, or start a new chat.
              </EmptyState>
            ) : activeMessages.length === 0 ? (
              <EmptyState icon={<MessageSquare size={24} />} title="This conversation is empty">Continue it in the Command Center.</EmptyState>
            ) : (
              <div className="transcript transcript-static">
                {activeMessages.map((m) => (
                  <div key={m.id} className={`msg msg-${m.role}`}>
                    {m.role === 'assistant' && <div className="msg-avatar">J</div>}
                    <div className="msg-content">
                      <div className="msg-meta">
                        <span>{m.role === 'assistant' ? (settings?.general.assistant_name?.trim() || 'JARVIS') : 'You'}</span>
                        <span className="msg-time">{formatDateTime(m.created_at)}</span>
                        {m.role === 'assistant' && m.route && <Badge tone={m.route === 'cloud' ? 'violet' : 'cyan'}>{titleCase(m.route)}</Badge>}
                        {m.role === 'assistant' && m.provider && <span className="msg-provider">{m.provider}{m.model ? ` · ${m.model}` : ''}</span>}
                      </div>
                      <div className="msg-text">{m.content}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Panel>
        </div>
      )}

      {tab === 'memories' && (
        <Panel
          eyebrow="Structured Memory"
          title="Saved Memories"
          icon={<BrainCircuit size={18} />}
          action={(
            <div className="inline-actions">
              <button type="button" className="btn btn-primary btn-sm" onClick={openAddMemory}><Plus size={14} /> Add memory</button>
            </div>
          )}
        >
          <div className="filter-bar">
            <div className="search-box">
              <Search size={15} />
              <input className="input input-flat" placeholder="Search memories…" value={memQ} onChange={(e) => setMemQ(e.target.value)} aria-label="Search memories" />
            </div>
            <select className="select select-sm" value={memKind} onChange={(e) => setMemKind(e.target.value)} aria-label="Filter memories by kind">
              <option value="">All kinds</option>
              {MEMORY_KINDS.map((k) => <option key={k} value={k}>{titleCase(k)}</option>)}
            </select>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => { void extractMemories(); }} disabled={extracting}>
              {extracting ? <Spinner size={14} /> : <Sparkles size={14} />} Extract
            </button>
          </div>
          {memError && <div className="inline-error"><TriangleAlert size={15} /> {memError}</div>}
          {memLoading && memories.length === 0 ? (
            <div className="skeleton-block"><Spinner size={16} /> Loading memories…</div>
          ) : memories.length === 0 ? (
            <EmptyState
              icon={<BrainCircuit size={24} />} title="No memories found"
              action={<button type="button" className="btn btn-primary btn-sm" onClick={openAddMemory}><Plus size={14} /> Add your first memory</button>}
            >
              Say “Remember that I prefer …” in chat, save a memory here, or extract facts from your latest conversation.
            </EmptyState>
          ) : (
            <div className="card-grid">
              {memories.map((m) => (
                <article key={m.id} className="memory-card">
                  <div className="memory-card-head">
                    <Badge tone="cyan">{titleCase(m.kind)}</Badge>
                    <div className="inline-actions">
                      <button type="button" className="icon-btn icon-btn-sm" onClick={() => openEditMemory(m)} aria-label="Edit memory" title="Edit memory"><Pencil size={14} /></button>
                      <button type="button" className="icon-btn icon-btn-sm icon-btn-danger" onClick={() => setDeleteMemTarget(m)} aria-label="Delete memory" title="Delete memory"><Trash2 size={14} /></button>
                    </div>
                  </div>
                  <p className="memory-content">{m.content}</p>
                  <div className="memory-foot">
                    <div className="chip-row">
                      {(m.tags || []).map((t) => <span key={t} className="tag">#{t}</span>)}
                    </div>
                    <span className="micro-note">{m.source || 'manual'} · {formatRelative(m.updated_at || m.created_at)}</span>
                  </div>
                </article>
              ))}
            </div>
          )}
        </Panel>
      )}

      {tab === 'notes' && (
        <div>
          {notesError && <div className="inline-error"><TriangleAlert size={15} /> {notesError}</div>}
          <div className="panel notes-toolbar-panel">
            <div className="filter-bar">
              <div className="search-box grow">
                <Search size={15} />
                <input className="input input-flat" placeholder="Search notes…" value={noteQ} onChange={(e) => setNoteQ(e.target.value)} aria-label="Search notes" />
              </div>
              <button type="button" className="btn btn-primary btn-sm" onClick={openAddNote}><Plus size={14} /> New note</button>
            </div>
          </div>
          {notesLoading && notes.length === 0 ? (
            <div className="skeleton-block"><Spinner size={16} /> Loading notes…</div>
          ) : notes.length === 0 ? (
            <Panel>
              <EmptyState
                icon={<StickyNote size={24} />} title="No notes yet"
                action={<button type="button" className="btn btn-primary btn-sm" onClick={openAddNote}><Plus size={14} /> Write a note</button>}
              >
                Notes are quick local documents. You can ask JARVIS to create one (“JARVIS, note that …”) or write it here.
              </EmptyState>
            </Panel>
          ) : (
            <div className="card-grid card-grid-notes">
              {notes.map((n) => (
                <article key={n.id} className="note-card">
                  <div className="note-card-head">
                    <h3>{n.title || 'Untitled note'}</h3>
                    <div className="inline-actions">
                      <button type="button" className="icon-btn icon-btn-sm" onClick={() => openEditNote(n)} aria-label="Edit note" title="Edit note"><Pencil size={14} /></button>
                      <button type="button" className="icon-btn icon-btn-sm icon-btn-danger" onClick={() => setDeleteNoteTarget(n)} aria-label="Delete note" title="Delete note"><Trash2 size={14} /></button>
                    </div>
                  </div>
                  <p className="note-content">{n.content}</p>
                  <div className="note-foot"><StatusDot tone="dim" /> {formatDateTime(n.updated_at || n.created_at)}</div>
                </article>
              ))}
            </div>
          )}
        </div>
      )}

      {/* memory modal */}
      <Modal
        open={memModalOpen} onClose={() => setMemModalOpen(false)}
        title={memEditing ? 'Edit memory' : 'Add memory'}
        footer={(
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setMemModalOpen(false)} disabled={memSaving}>Cancel</button>
            <button type="submit" form="memory-form" className="btn btn-primary" disabled={memSaving || !memContent.trim()}>
              {memSaving && <Spinner size={14} />} {memEditing ? 'Save changes' : 'Save memory'}
            </button>
          </>
        )}
      >
        <form id="memory-form" onSubmit={(e) => { void saveMemory(e); }} className="form-stack">
          <Field label="Memory content" required>
            <textarea className="input textarea" rows={4} value={memContent} onChange={(e) => setMemContent(e.target.value)} placeholder="Example: My favorite editor is VS Code." autoFocus />
          </Field>
          <Field label="Kind">
            <select className="input" value={memDraftKind} onChange={(e) => setMemDraftKind(e.target.value)}>
              {MEMORY_KINDS.map((k) => <option key={k} value={k}>{titleCase(k)}</option>)}
            </select>
          </Field>
          <Field label="Tags" hint="Separate tags with commas.">
            <input className="input" value={memTags} onChange={(e) => setMemTags(e.target.value)} placeholder="work, editor, preferences" />
          </Field>
        </form>
      </Modal>

      {/* note modal */}
      <Modal
        open={noteModalOpen} onClose={() => setNoteModalOpen(false)}
        title={noteEditing ? 'Edit note' : 'New note'}
        footer={(
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setNoteModalOpen(false)} disabled={noteSaving}>Cancel</button>
            <button type="submit" form="note-form" className="btn btn-primary" disabled={noteSaving || (!noteTitle.trim() && !noteContent.trim())}>
              {noteSaving && <Spinner size={14} />} {noteEditing ? 'Save changes' : 'Create note'}
            </button>
          </>
        )}
      >
        <form id="note-form" onSubmit={(e) => { void saveNote(e); }} className="form-stack">
          <Field label="Title">
            <input className="input" value={noteTitle} onChange={(e) => setNoteTitle(e.target.value)} placeholder="Project ideas" autoFocus />
          </Field>
          <Field label="Content">
            <textarea className="input textarea" rows={8} value={noteContent} onChange={(e) => setNoteContent(e.target.value)} placeholder="Write anything you want JARVIS to keep…" />
          </Field>
        </form>
      </Modal>

      <ConfirmDialog
        open={!!deleteConvTarget} onClose={() => setDeleteConvTarget(null)} onConfirm={() => { void confirmDeleteConversation(); }}
        title="Delete this conversation?" confirmLabel="Delete" tone="danger" busy={deleteConvBusy}
      >
        The full transcript and messages will be permanently removed from the local database.
      </ConfirmDialog>
      <ConfirmDialog
        open={!!deleteMemTarget} onClose={() => setDeleteMemTarget(null)} onConfirm={() => { void confirmDeleteMemory(); }}
        title="Delete this memory?" confirmLabel="Delete" tone="danger"
      >
        “{deleteMemTarget?.content}” will be permanently removed from local memory.
      </ConfirmDialog>
      <ConfirmDialog
        open={!!deleteNoteTarget} onClose={() => setDeleteNoteTarget(null)} onConfirm={() => { void confirmDeleteNote(); }}
        title="Delete this note?" confirmLabel="Delete" tone="danger"
      >
        “{deleteNoteTarget?.title}” will be permanently removed.
      </ConfirmDialog>
    </div>
  );
}
