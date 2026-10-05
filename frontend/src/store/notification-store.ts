import { create } from "zustand";
import type { Notification } from "@/lib/types";
import {
  fetchNotifications,
  markNotificationRead,
  markAllNotificationsRead,
  fetchUnreadCount,
} from "@/lib/api";

interface NotificationState {
  notifications: Notification[];
  unreadCount: number;
  isLoading: boolean;
  error: string | null;

  fetchNotifications: () => Promise<void>;
  fetchUnreadCount: () => Promise<void>;
  markRead: (id: string) => Promise<void>;
  markAllRead: () => Promise<void>;
}

export const useNotificationStore = create<NotificationState>()((set) => ({
  notifications: [],
  unreadCount: 0,
  isLoading: false,
  error: null,

  fetchNotifications: async () => {
    set({ isLoading: true, error: null });
    try {
      const items = await fetchNotifications();
      const unread = items.filter((n) => !n.is_read).length;
      set({ notifications: items, unreadCount: unread, isLoading: false });
    } catch (error) {
      set({ isLoading: false, error: error instanceof Error ? error.message : "Could not load notifications." });
    }
  },

  fetchUnreadCount: async () => {
    try {
      const res = await fetchUnreadCount();
      set({ unreadCount: res.count });
    } catch (error) {
      set({ error: error instanceof Error ? error.message : "Could not update notifications." });
    }
  },

  markRead: async (id: string) => {
    try {
      await markNotificationRead(id);
      set((state) => ({
        notifications: state.notifications.map((n) =>
          n.id === id ? { ...n, is_read: true } : n
        ),
        unreadCount: Math.max(0, state.unreadCount - 1),
      }));
    } catch (error) {
      set({ error: error instanceof Error ? error.message : "Could not mark notification as read." });
    }
  },

  markAllRead: async () => {
    try {
      await markAllNotificationsRead();
      set((state) => ({
        notifications: state.notifications.map((n) => ({ ...n, is_read: true })),
        unreadCount: 0,
      }));
    } catch (error) {
      set({ error: error instanceof Error ? error.message : "Could not mark notifications as read." });
    }
  },
}));
