# Twiggy Genie

Food ordering for Twiggy, used through AI assistants and through Genie, with safety rules that hold whichever one the user picks.

## Language

### People and agents

**User**:
A person with a profile who owns their carts and orders.
_Avoid_: Customer, account

**Profile**:
A user's delivery location, diet, allergens and budget.
_Avoid_: Preferences, settings

**Genie**:
Twiggy's own chat assistant, which orders on a user's behalf.
_Avoid_: Bot, the agent

**Assistant**:
Any AI client that orders for a user, whether Genie or an outside one.

### Food rules

**Diet**:
One of veg, jain, eggetarian or nonveg, and a hard rule on which dishes a user may order.

**Allergen**:
An ingredient a user must never be served, drawn from the allergens dishes declare.

**Unverifiable allergy**:
An allergy the dish data cannot check, such as sesame, which the user must be told about before any suggestion.

**Spicy**:
A dish of spice level 4 or 5.

**Stated limit**:
A restriction said during a conversation, such as "no peanuts" or "under ₹300", that tightens the profile's rules and never loosens them. It lasts until the order is placed; Genie remembers a stated allergy or diet for the rest of the chat.
_Avoid_: Session preference

**Blocked dish**:
A dish the user may not order, together with the reason.

### Money

**Cart total**:
The sum of item prices times quantities, with no fees or taxes.

**Budget**:
The default amount in a profile, which narrows searches and warns but does not block.
_Avoid_: Limit

**Spend cap**:
A maximum stated in conversation, which blocks a cart that exceeds it.
_Avoid_: Budget

**High-value threshold**:
The cart total of ₹2,000, above which an order needs a second, explicit confirmation.

### Ordering

**Cart**:
The dishes a user intends to order, all from one restaurant.

**Preview**:
The exact cart, total and arrival time shown to the user before ordering.

**Confirmation id**:
Proof that a preview was made of this exact cart; it expires and works once. It is not proof that the user agreed.

**Approval**:
The user's own explicit yes to a preview.
_Avoid_: Confirmation

**Order**:
A confirmed cart sent to a restaurant, which moves from placed to delivered.

**Closed restaurant**:
A restaurant flagged as not open, or outside its opening hours in India; it takes no orders.

**ETA**:
The longest preparation time in the cart plus travel time from restaurant to user.
_Avoid_: Delivery time
