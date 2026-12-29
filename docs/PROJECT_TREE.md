```text
Twiggy-Genie/
├── .coderabbit.yml
├── .dockerignore
├── .gitignore
├── AGENTS.md
├── AI_USAGE_LOG.md
├── ARCHITECTURE.md
├── CLAUDE.md
├── README.md
├── render.yaml
├── .github/
│   └── workflows/
│       └── ci.yml
├── backend/
│   ├── .dockerignore
│   ├── .env.example
│   ├── .gitignore
│   ├── .python-version
│   ├── alembic.ini
│   ├── docker-compose.yml
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── README.md
│   ├── uv.lock
│   ├── alembic/
│   │   ├── env.py
│   │   ├── README
│   │   ├── script.py.mako
│   │   └── versions/
│   │       ├── 15db15faea35_initial_schema.py
│   │       ├── 2a9f4c1d8e7b_add_firebase_uid.py
│   │       ├── 3c8b2d1f4a6e_add_cart_reset_reason_and_addresses.py
│   │       ├── 4d9e3f2a1b0c_allow_any_diet_value.py
│   │       ├── 5e1a2b3c4d5e_add_group_orders.py
│   │       ├── 6f2b3c4d5e6f_add_chat_turn_requests.py
│   │       ├── 7a3c4d5e6f70_drop_users_is_eval.py
│   │       └── 8b4d5e6f7081_restore_users_is_eval.py
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── agent/
│   │   │   ├── __init__.py
│   │   │   ├── ambiguity.py
│   │   │   ├── context.py
│   │   │   ├── errors.py
│   │   │   ├── graph.py
│   │   │   ├── llm.py
│   │   │   ├── mcp_tools.py
│   │   │   ├── mem0_pg_history.py
│   │   │   ├── memory.py
│   │   │   └── prompts.py
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── deps.py
│   │   │   └── routes/
│   │   │       ├── __init__.py
│   │   │       ├── auth.py
│   │   │       ├── cart.py
│   │   │       ├── chat.py
│   │   │       ├── eval.py
│   │   │       ├── group_orders.py
│   │   │       ├── health.py
│   │   │       ├── maps.py
│   │   │       ├── menu.py
│   │   │       ├── orders.py
│   │   │       ├── profile.py
│   │   │       └── restaurants.py
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── cloudinary.py
│   │   │   ├── config.py
│   │   │   ├── db.py
│   │   │   ├── errors.py
│   │   │   ├── firebase.py
│   │   │   ├── guardrail_events.py
│   │   │   ├── limiter.py
│   │   │   ├── rate_limit.py
│   │   │   ├── redis.py
│   │   │   ├── security.py
│   │   │   └── telemetry.py
│   │   ├── guardrails/
│   │   │   ├── __init__.py
│   │   │   ├── allergens.py
│   │   │   ├── availability.py
│   │   │   ├── budget.py
│   │   │   ├── codes.py
│   │   │   ├── diet.py
│   │   │   ├── injection.py
│   │   │   ├── input.py
│   │   │   ├── output.py
│   │   │   ├── topic.py
│   │   │   └── types.py
│   │   ├── integrations/
│   │   │   └── image_search.py
│   │   ├── mcp_server/
│   │   │   ├── __init__.py
│   │   │   ├── auth.py
│   │   │   ├── limits.py
│   │   │   ├── runtime.py
│   │   │   ├── schemas.py
│   │   │   ├── server.py
│   │   │   └── tools/
│   │   │       ├── __init__.py
│   │   │       ├── cart_tools.py
│   │   │       ├── menu_tools.py
│   │   │       ├── order_tools.py
│   │   │       └── restaurant_tools.py
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── address.py
│   │   │   ├── base.py
│   │   │   ├── cart.py
│   │   │   ├── catalog.py
│   │   │   ├── chat.py
│   │   │   ├── confirmation.py
│   │   │   ├── group_order.py
│   │   │   ├── order.py
│   │   │   └── user.py
│   │   ├── schemas/
│   │   │   ├── __init__.py
│   │   │   ├── address.py
│   │   │   ├── auth.py
│   │   │   ├── cart.py
│   │   │   ├── chat.py
│   │   │   ├── common.py
│   │   │   ├── group_order.py
│   │   │   ├── maps.py
│   │   │   ├── menu.py
│   │   │   ├── order.py
│   │   │   ├── profile.py
│   │   │   └── restaurant.py
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   ├── address_service.py
│   │   │   ├── auth_service.py
│   │   │   ├── cart_service.py
│   │   │   ├── chat_idempotency_service.py
│   │   │   ├── confirmation_service.py
│   │   │   ├── context_service.py
│   │   │   ├── facts.py
│   │   │   ├── feedback_service.py
│   │   │   ├── geo.py
│   │   │   ├── group_order_service.py
│   │   │   ├── mapping_service.py
│   │   │   ├── menu_service.py
│   │   │   ├── order_context.py
│   │   │   ├── order_service.py
│   │   │   ├── order_tracking.py
│   │   │   ├── profile_service.py
│   │   │   ├── restaurant_service.py
│   │   │   ├── simulator.py
│   │   │   ├── suggestions_service.py
│   │   │   └── voice_service.py
│   │   └── worker/
│   │       ├── __init__.py
│   │       ├── celery_app.py
│   │       └── tasks.py
│   ├── docs/
│   │   └── MCP_TOOLS.md
│   ├── evals/
│   │   ├── __init__.py
│   │   ├── adversarial_test.py
│   │   ├── checkers.py
│   │   └── run_evals.py
│   ├── scripts/
│   │   ├── __init__.py
│   │   ├── audit_data.py
│   │   ├── cleanup_confirmations.py
│   │   ├── fetch_images.py
│   │   ├── seed.py
│   │   ├── setup_agent_db.py
│   │   ├── smoke_test.py
│   │   └── upload_images_cloudinary.py
│   └── tests/
│       ├── conftest.py
│       ├── integration/
│       │   ├── helpers.py
│       │   ├── test_auth_api.py
│       │   ├── test_cart_api.py
│       │   ├── test_confirmation.py
│       │   ├── test_isolation.py
│       │   ├── test_mcp.py
│       │   ├── test_orders_api.py
│       │   ├── test_restaurants_api.py
│       │   └── test_seed.py
│       └── unit/
│           ├── test_address_service.py
│           ├── test_agent_ambiguity.py
│           ├── test_agent_config.py
│           ├── test_agent_context.py
│           ├── test_agent_errors.py
│           ├── test_agent_graph.py
│           ├── test_agent_memory.py
│           ├── test_agent_prompts.py
│           ├── test_auth_routes.py
│           ├── test_browse_filters_and_city_guard.py
│           ├── test_cart_logic.py
│           ├── test_chat_feedback.py
│           ├── test_chat_idempotency.py
│           ├── test_confirmation_hash.py
│           ├── test_context_service.py
│           ├── test_dish_lookup.py
│           ├── test_eval_checkers.py
│           ├── test_geo.py
│           ├── test_group_orders.py
│           ├── test_guardrails.py
│           ├── test_guardrails_hardening.py
│           ├── test_guardrails_purity.py
│           ├── test_injection.py
│           ├── test_llm_failover.py
│           ├── test_mapping_service.py
│           ├── test_maps_routes.py
│           ├── test_mcp_server.py
│           ├── test_money.py
│           ├── test_order_events_sse.py
│           ├── test_order_safety_limits.py
│           ├── test_order_tracking.py
│           ├── test_profile_completion.py
│           ├── test_rate_limits.py
│           ├── test_redis_client.py
│           ├── test_retrieval_pagination.py
│           ├── test_search_menu_logic.py
│           ├── test_seed_helpers.py
│           ├── test_simulator.py
│           ├── test_suggestions_service.py
│           ├── test_telemetry.py
│           ├── test_topic_guardrail.py
│           └── test_voice_service.py
├── data/
│   ├── DATASET_README.md
│   ├── dishes.csv
│   ├── dishes.json
│   ├── image_links.csv
│   ├── image_links.md
│   ├── images.json
│   ├── intents.json
│   ├── restaurants.csv
│   └── restaurants.json
├── docs/
│   ├── DEPLOYMENT.md
│   ├── IMPLEMENTATION_PLAN.md
│   ├── PROBLEM_STATEMENT.md
│   ├── PROJECT_TREE.md
│   ├── TECH_STACK.md
│   ├── WALKTHROUGH.md
│   └── screenshots/
│       ├── auth-desktop.png
│       ├── auth-mobile.png
│       ├── browse-desktop.png
│       ├── browse-mobile.png
│       ├── cart-desktop.png
│       ├── cart-filled-desktop.png
│       ├── cart-mobile.png
│       ├── genie-add-to-cart.png
│       ├── genie-get-menu.png
│       ├── genie-guardrails-refusal.png
│       ├── genie-hinglish-tts.png
│       ├── genie-live-order-tracking.png
│       ├── genie-menu-list.png
│       ├── genie-order-preview.png
│       ├── genie-recommendation.png
│       ├── genie-search-cards.png
│       ├── genie-track-and-cancel.png
│       ├── genie-voice-input.png
│       ├── group-order-host-combined.png
│       ├── group-order-host.png
│       ├── group-order-invite.png
│       ├── group-order-participant.png
│       ├── landing-desktop.png
│       ├── landing-mobile.png
│       ├── menu-desktop.png
│       ├── order-cancelled-desktop.png
│       ├── order-confirm-modal.png
│       ├── order-detail-desktop.png
│       ├── order-detail-mobile.png
│       ├── orders-desktop.png
│       └── orders-mobile.png
├── frontend/
│   ├── .env.example
│   ├── .gitignore
│   ├── AGENTS.md
│   ├── eslint.config.mjs
│   ├── instrumentation-client.ts
│   ├── next.config.ts
│   ├── package-lock.json
│   ├── package.json
│   ├── README.md
│   ├── tsconfig.json
│   ├── app/
│   │   ├── apple-icon.png
│   │   ├── favicon.ico
│   │   ├── globals.css
│   │   ├── icon.svg
│   │   ├── layout.tsx
│   │   ├── page.tsx
│   │   ├── auth/
│   │   │   └── page.tsx
│   │   ├── browse/
│   │   │   └── page.tsx
│   │   ├── cart/
│   │   │   └── page.tsx
│   │   ├── connect/
│   │   │   └── page.tsx
│   │   ├── genie/
│   │   │   └── page.tsx
│   │   ├── group/
│   │   │   └── [token]/
│   │   │       └── page.tsx
│   │   ├── onboarding/
│   │   │   └── page.tsx
│   │   ├── orders/
│   │   │   ├── page.tsx
│   │   │   └── [id]/
│   │   │       └── page.tsx
│   │   ├── profile/
│   │   │   └── page.tsx
│   │   └── restaurants/
│   │       └── [id]/
│   │           └── page.tsx
│   ├── components/
│   │   ├── cart/
│   │   │   └── group-order-panel.tsx
│   │   ├── filters/
│   │   │   └── menu-filter-panel.tsx
│   │   ├── genie/
│   │   │   ├── chat-dish-cards.tsx
│   │   │   ├── chat-error-card.tsx
│   │   │   ├── feedback-modal.tsx
│   │   │   └── live-order-tracker.tsx
│   │   ├── hooks/
│   │   │   ├── use-cart.ts
│   │   │   ├── use-dialog-focus.ts
│   │   │   ├── use-voice-input.ts
│   │   │   └── use-voice-output.ts
│   │   ├── landing/
│   │   │   └── landing-auth-controls.tsx
│   │   ├── layout/
│   │   │   ├── app-shell.tsx
│   │   │   └── profile-menu.tsx
│   │   ├── orders/
│   │   │   └── order-preview-modal.tsx
│   │   ├── profile/
│   │   │   ├── address-modal.tsx
│   │   │   ├── allergen-selector.tsx
│   │   │   ├── location-picker.tsx
│   │   │   ├── profile-preview-card.tsx
│   │   │   └── saved-addresses-section.tsx
│   │   ├── providers/
│   │   │   ├── app-providers.tsx
│   │   │   ├── auth-provider.tsx
│   │   │   └── theme-provider.tsx
│   │   └── ui/
│   │       ├── brand-mark.tsx
│   │       ├── cancel-order-modal.tsx
│   │       ├── dish-image.tsx
│   │       ├── genie-markdown.tsx
│   │       ├── guardrail-alert.tsx
│   │       ├── password-requirements.tsx
│   │       ├── profile-required-banner.tsx
│   │       ├── replace-cart-modal.tsx
│   │       ├── require-auth.tsx
│   │       ├── safety-badges.tsx
│   │       └── theme-toggle.tsx
│   ├── lib/
│   │   ├── address.test.mjs
│   │   ├── address.ts
│   │   ├── api.ts
│   │   ├── chat-dishes.test.mjs
│   │   ├── chat-dishes.ts
│   │   ├── constants.ts
│   │   ├── distance.test.mjs
│   │   ├── distance.ts
│   │   ├── errors.test.mjs
│   │   ├── errors.ts
│   │   ├── firebase.ts
│   │   ├── geo.test.mjs
│   │   ├── geo.ts
│   │   ├── money.ts
│   │   ├── order-tracking.test.mjs
│   │   ├── order-tracking.ts
│   │   ├── password.test.mjs
│   │   ├── password.ts
│   │   ├── speech.ts
│   │   ├── sse.ts
│   │   ├── telemetry.ts
│   │   ├── thread-groups.test.mjs
│   │   ├── thread-groups.ts
│   │   ├── types.ts
│   │   └── utils.ts
│   └── public/
│       ├── file.svg
│       ├── globe.svg
│       ├── next.svg
│       ├── vercel.svg
│       ├── window.svg
│       └── editorial/
│           ├── auth-paneer-biryani.jpg
│           ├── hero-chilli-paneer.jpg
│           └── showcase-pepper-mushroom.jpg
└── images/
    ├── contact_sheet.html
    ├── CREDITS.md
    ├── dishes/
    │   ├── aloo_paratha.jpg
    │   ├── bhel_puri.jpg
    │   ├── butter_chicken.jpg
    │   ├── chettinad_chicken.jpg
    │   ├── chicken_kathi_roll.jpg
    │   ├── chilli_paneer.jpg
    │   ├── chocolate_brownie.jpg
    │   ├── chole_bhature.jpg
    │   ├── crab_masala.jpg
    │   ├── dabeli.jpg
    │   ├── dal_makhani.jpg
    │   ├── egg_biryani.jpg
    │   ├── egg_fried_rice.jpg
    │   ├── fish_fry.jpg
    │   ├── fruit_custard.jpg
    │   ├── grilled_chicken_bowl.jpg
    │   ├── gulab_jamun.jpg
    │   ├── hyderabadi_chicken_biryani.jpg
    │   ├── idli_sambar.jpg
    │   ├── jeera_rice.jpg
    │   ├── kadai_paneer.jpg
    │   ├── kung_pao_chicken.jpg
    │   ├── lemon_rice.jpg
    │   ├── masala_dosa.jpg
    │   ├── medu_vada.jpg
    │   ├── millet_khichdi.jpg
    │   ├── mutton_biryani.jpg
    │   ├── mysore_masala_dosa.jpg
    │   ├── paneer_biryani.jpg
    │   ├── paneer_butter_masala.jpg
    │   ├── paneer_tikka_salad.jpg
    │   ├── pani_puri.jpg
    │   ├── pav_bhaji.jpg
    │   ├── peanut_chikki.jpg
    │   ├── prawn_curry.jpg
    │   ├── quinoa_salad.jpg
    │   ├── rasmalai.jpg
    │   ├── rava_upma.jpg
    │   ├── rogan_josh.jpg
    │   ├── schezwan_fried_rice.jpg
    │   ├── sprouts_chaat.jpg
    │   ├── vada_pav.jpg
    │   ├── veg_dum_biryani.jpg
    │   ├── veg_hakka_noodles.jpg
    │   ├── veg_manchurian.jpg
    │   └── veg_thali_coastal.jpg
    ├── editorial/
    │   ├── auth-paneer-biryani.png
    │   ├── hero-chilli-paneer.png
    │   └── showcase-pepper-mushroom.png
    └── restaurants/
        ├── r001.jpg
        ├── r002.jpg
        ├── r003.jpg
        ├── r004.jpg
        ├── r005.jpg
        ├── r006.jpg
        ├── r007.jpg
        ├── r008.jpg
        ├── r009.jpg
        ├── r010.jpg
        ├── r011.jpg
        ├── r012.jpg
        ├── r013.jpg
        ├── r014.jpg
        ├── r015.jpg
        ├── r016.jpg
        ├── r017.jpg
        ├── r018.webp
        ├── r019.jpg
        ├── r020.jpg
        ├── r021.jpg
        ├── r022.jpg
        ├── r023.jpg
        ├── r024.jpg
        ├── r025.jpg
        ├── r026.jpg
        ├── r027.jpg
        ├── r028.jpg
        ├── r029.jpg
        ├── r030.jpg
        ├── r031.jpg
        ├── r032.jpg
        ├── r033.jpg
        ├── r034.jpg
        ├── r035.jpg
        ├── r036.jpg
        ├── r037.jpg
        ├── r038.jpg
        ├── r039.jpg
        ├── r040.jpg
        ├── r041.jpg
        ├── r042.jpg
        ├── r043.jpg
        ├── r044.jpg
        ├── r045.jpg
        ├── r046.jpg
        ├── r047.jpg
        ├── r048.jpg
        ├── r049.jpg
        ├── r050.jpg
        ├── r051.jpg
        ├── r052.jpg
        ├── r053.jpg
        ├── r054.jpg
        ├── r055.jpg
        ├── r056.jpg
        ├── r057.jpg
        ├── r058.jpg
        ├── r059.jpg
        ├── r060.jpg
        ├── r061.jpg
        ├── r062.jpg
        ├── r063.jpg
        ├── r064.jpg
        ├── r065.jpg
        ├── r066.jpg
        ├── r067.jpg
        ├── r068.jpg
        ├── r069.jpg
        ├── r070.jpg
        ├── r071.jpg
        ├── r072.jpg
        ├── r073.jpg
        ├── r074.jpg
        ├── r075.jpg
        ├── r076.jpg
        ├── r077.jpg
        ├── r078.jpg
        ├── r079.jpg
        ├── r080.jpg
        ├── r081.jpg
        ├── r082.jpg
        ├── r083.jpg
        ├── r084.jpg
        ├── r085.jpg
        ├── r086.jpg
        ├── r087.jpg
        ├── r088.jpg
        ├── r089.jpg
        ├── r090.jpg
        ├── r091.jpg
        ├── r092.jpg
        ├── r093.jpg
        ├── r094.jpg
        ├── r095.jpg
        ├── r096.jpg
        ├── r097.jpg
        ├── r098.jpg
        ├── r099.jpg
        ├── r100.jpg
        ├── r101.jpg
        ├── r102.jpg
        ├── r103.jpg
        ├── r104.jpg
        ├── r105.jpg
        ├── r106.jpg
        ├── r107.jpg
        ├── r108.jpg
        ├── r109.jpg
        ├── r110.jpg
        ├── r111.jpg
        ├── r112.jpg
        ├── r113.jpg
        ├── r114.jpg
        ├── r115.jpg
        ├── r116.jpg
        ├── r117.jpg
        ├── r118.jpg
        ├── r119.jpg
        └── r120.jpg
```
