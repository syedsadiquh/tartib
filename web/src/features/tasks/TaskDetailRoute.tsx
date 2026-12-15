"use client";

import { useNavigate } from "@/shell/useNavigate";
import { TasksScreen } from "./index";
import { TaskDetailDrawer } from "./TaskDetailDrawer";

/**
 * `/tasks/:id` (WEB-15): the list stays mounted and the detail drawer opens
 * beside it, so closing the drawer is just navigating back to the list.
 */
export function TaskDetailRoute({ taskId }: { taskId: string }) {
  const navigate = useNavigate();
  return (
    <div className="flex items-start">
      <div className="min-w-0 flex-1">
        <TasksScreen />
      </div>
      <div className="sticky top-0 pt-4 pr-4">
        <TaskDetailDrawer taskId={taskId} onClose={() => navigate("/tasks")} />
      </div>
    </div>
  );
}
