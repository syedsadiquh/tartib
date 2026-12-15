import { TaskDetailRoute } from "@/features/tasks/TaskDetailRoute";

/** `/tasks/:id` — the tasks list with the WEB-15 detail drawer open. */
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <TaskDetailRoute taskId={id} />;
}
