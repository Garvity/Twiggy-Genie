"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/components/providers/auth-provider";
import type { CartAddRequest } from "@/lib/types";

export function useCart() {
  const { token, isAuthenticated } = useAuth();
  return useQuery({
    queryKey: ["cart", token],
    queryFn: () => api.getCart(),
    enabled: Boolean(token && isAuthenticated),
  });
}

export function useAddToCart() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: ["cart-mutate"],
    mutationFn: (payload: CartAddRequest) => api.addCartItem(payload),
    onSuccess: (updatedCart) => {
      queryClient.setQueriesData({ queryKey: ["cart"] }, updatedCart);
    },
  });
}

export function useRemoveFromCart() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: ["cart-mutate"],
    mutationFn: (dishId: string) => api.removeCartItem(dishId),
    onSuccess: (updatedCart) => {
      queryClient.setQueriesData({ queryKey: ["cart"] }, updatedCart);
    },
  });
}

export function useClearCart() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: ["cart-mutate"],
    mutationFn: () => api.clearCart(),
    onSuccess: (updatedCart) => {
      queryClient.setQueriesData({ queryKey: ["cart"] }, updatedCart);
    },
  });
}
