import { useState, useEffect } from "react";
import {
  DndContext,
  PointerSensor,
  TouchSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import { CSS } from "@dnd-kit/utilities";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

function DraggableItem({ item, assignedNames }) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: item.id,
  });

  const style = {
    transform: CSS.Translate.toString(transform),
    opacity: isDragging ? 0.65 : 1,
    padding: "10px 12px",
    border: "1px solid #d1d5db",
    borderRadius: "8px",
    background: "#fff",
    marginBottom: "8px",
    touchAction: "none",
    cursor: "grab",
  };

  return (
    <div ref={setNodeRef} style={style} {...listeners} {...attributes}>
      <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 600 }}>
        <span>{item.name}</span>
        <span>${item.price.toFixed(2)}</span>
      </div>
      <div style={{ fontSize: "12px", color: "#4b5563", marginTop: "4px" }}>
        {assignedNames.length ? `Assigned: ${assignedNames.join(", ")}` : "Unassigned — drag to a person"}
      </div>
    </div>
  );
}

function ParticipantBucket({ participant, totalOwed, assignedItems, onUnassign }) {
  const { isOver, setNodeRef } = useDroppable({
    id: participant.id,
  });

  return (
    <div
      ref={setNodeRef}
      style={{
        padding: "12px",
        borderRadius: "10px",
        border: isOver ? "2px solid #2563eb" : "1px solid #cbd5e1",
        background: isOver ? "#eff6ff" : "#f8fafc",
        minHeight: "110px",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", marginBottom: "8px" }}>
        <strong>{participant.name}</strong>
        <strong>${totalOwed.toFixed(2)}</strong>
      </div>

      {assignedItems.length === 0 ? (
        <div style={{ fontSize: "12px", color: "#64748b" }}>Drop items here</div>
      ) : (
        assignedItems.map((item) => (
          <div
            key={item.id}
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              fontSize: "13px",
              background: "#fff",
              padding: "6px 8px",
              borderRadius: "6px",
              marginBottom: "6px",
              border: "1px solid #e2e8f0",
            }}
          >
            <span>
              {item.name}{" "}
              {item.splitCount > 1 ? `(${(item.price / item.splitCount).toFixed(2)} ea)` : ""}
            </span>
            <button
              type="button"
              onClick={() => onUnassign(item.id, participant.id)}
              style={{ fontSize: "11px", cursor: "pointer" }}
            >
              Remove
            </button>
          </div>
        ))
      )}
    </div>
  );
}

export default function App() {
  const [session, setSession] = useState(null);
  const [nameInput, setNameInput] = useState("");
  const [status, setStatus] = useState("");

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 120, tolerance: 6 } })
  );

  // 1. Shared loader for initial URL load + refresh + manual join
  async function loadSession(sessionId) {
    setStatus("Loading session...");
    const res = await fetch(`${API_BASE}/api/sessions/${sessionId}`);
    if (res.ok) {
      const data = await res.json();
      setSession(data);
      setStatus("");
    } else {
      setStatus("Session not found.");
    }
  }

  // 2. Read ?session= on mount
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const urlSessionId = params.get("session");
    if (urlSessionId) {
      loadSession(urlSessionId);
    }
  }, []);

  async function handleReceiptCapture(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    
    setStatus("Scanning receipt...");
    const formData = new FormData();
    formData.append("file", file);

    const res = await fetch(`${API_BASE}/api/sessions/scan`, {
      method: "POST",
      body: formData,
    });
    if (res.ok) {
      const data = await res.json();
      setSession(data);
      setStatus("");

    // 3. Put the session_id in the URL after scanning
      const newUrl = `${window.location.pathname}?session=${data.session_id}`;
      window.history.replaceState({}, "", newUrl);
    } else {
      setStatus("Could not scan receipt.");
    }
    
  }

  async function handleAddParticipant(e) {
    e.preventDefault();
    if (!session || !nameInput.trim()) return;
    const res = await fetch(`${API_BASE}/api/sessions/${session.session_id}/participants`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: nameInput.trim() }),
    });
    if (res.ok) {
      setSession(await res.json());
      setNameInput("");
    }
  }

  async function setAssignment(itemId, participantId, assigned) {
    if (!session) return;
    const res = await fetch(`${API_BASE}/api/sessions/${session.session_id}/assignments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ item_id: itemId, participant_id: participantId, assigned }),
    });
    if (res.ok) {
      setSession(await res.json());
    }
  }

  function handleDragEnd(event) {
    const { active, over } = event;
    if (!over) return;
    setAssignment(String(active.id), String(over.id), true);
  }

  const participantMap = Object.fromEntries(
    (session?.participants || []).map((p) => [p.id, p.name])
  );

  return (
    <div style={{ maxWidth: "900px", margin: "0 auto", padding: "16px", fontFamily: "sans-serif" }}>
      <h1>Happy Ours</h1>

      <label
        style={{
          display: "inline-block",
          padding: "12px 16px",
          background: "#111827",
          color: "#fff",
          borderRadius: "8px",
          cursor: "pointer",
          fontWeight: 600,
        }}
      >
        Scan Receipt with Camera
        <input
          type="file"
          accept="image/*"
          capture="environment"
          onChange={handleReceiptCapture}
          style={{ display: "none" }}
        />
      </label>

      {status && <p>{status}</p>}

      {session && (
        <>
          <p style={{ color: "#4b5563" }}>
            Session <code>{session.session_id}</code> · {session.merchant} · Subtotal $
            {session.subtotal.toFixed(2)} + Tax ${session.tax.toFixed(2)} + Tip $
            {session.tip.toFixed(2)}
          </p>

          <form onSubmit={handleAddParticipant} style={{ display: "flex", gap: "8px", marginBottom: "20px" }}>
            <input
              type="text"
              placeholder="Add your name to the check"
              value={nameInput}
              onChange={(e) => setNameInput(e.target.value)}
              style={{ padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", flex: 1 }}
            />
            <button type="submit" style={{ padding: "8px 14px", borderRadius: "6px", cursor: "pointer" }}>
              Join Check
            </button>
          </form>

          <DndContext sensors={sensors} onDragEnd={handleDragEnd}>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: "20px" }}>
              <div>
                <h2>Receipt Items</h2>
                {session.items.map((item) => {
                  const ids = session.assignments[item.id] || [];
                  const names = ids.map((id) => participantMap[id]).filter(Boolean);
                  return <DraggableItem key={item.id} item={item} assignedNames={names} />;
                })}
              </div>

              <div>
                <h2>People ({session.participants.length})</h2>
                <div style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
                  {session.participants.map((p) => {
                    const assignedItems = session.items
                      .filter((it) => (session.assignments[it.id] || []).includes(p.id))
                      .map((it) => ({
                        ...it,
                        splitCount: (session.assignments[it.id] || []).length,
                      }));

                    return (
                      <ParticipantBucket
                        key={p.id}
                        participant={p}
                        totalOwed={session.totals_by_participant[p.id] || 0}
                        assignedItems={assignedItems}
                        onUnassign={(itemId, pid) => setAssignment(itemId, pid, false)}
                      />
                    );
                  })}
                </div>
              </div>
            </div>
          </DndContext>
        </>
      )}
    </div>
  );
}