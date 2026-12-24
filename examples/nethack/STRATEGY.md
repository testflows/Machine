<!--
Copyright 2026 Katteli Inc.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
-->

# NetHack strategy

What experienced players know, for the program and the model that play the
game: one topic for each entry of the
[NetHackWiki Strategy page](https://nethackwiki.com/wiki/Strategy), in its
groups, then the dungeon's phases and the techniques a machine adds. Each
topic lists when it applies, what is true, what to do and what not to do, and
the pages it comes from. It is a summary in our own words; the wiki pages are
the reference.

The game is NetHack 3.6.7 and the character a lawful dwarven Valkyrie, the
default of `run.py`. Several wiki pages describe 3.4.3 or the coming 3.7;
where 3.6.7 differs, the topic says so, and a number the pages disagree on is
given with both values.

`actions/strategy.py` reads this file by its `###` headings. It names the
topics that apply to a screen, from the status line, the message and the
map, and every step of a path keeps the topics of its screen.
`./run.py strategy` lists the situations it recognizes and
`./run.py strategy nutrition` prints a topic.

## Playing to ascend

### The branch plan

Before spending a turn on the next destination, check the current hero.

- **Survive.** Check fatal conditions, HP loss, adjacent threats and a way
  out. Cure or rewind first. Retreat behind a corner or close a door before
  resting, eating or managing equipment. Check the next screen for pursuit.
  Prayer is unsafe in Gehennom. Elbereth fails there and in the endgame.
  See NetHack 3.6.7 [pray.c](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/pray.c#Line1902)
  and [monmove.c](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/monmove.c#Line175).
- **Recover below half HP.** Stabilize fatal conditions and hunger first.
  Break contact behind a corner or closed door. Wait one command at a
  time while safe, checking pursuit, hunger and HP after each. At XL 10+
  natural healing ticks every third game turn. Count game turns, not keys.
  Compare net recovery over a healing tick. Rewind theft or heavy loss. Resume
  the route at half health or better. If cover is unavailable, dodge while
  healing or try a healthier earlier approach.
- **Maintain supplies.** Check hunger, burden and usable escape tools.
  Autopickup is off. Inspect piles on safe squares with look. Select useful
  items with pickup and verify the result. Carry spare food. Treat unknown
  charges as uncertain and spent tools as unavailable. Drop expendable
  weight before losing speed. Never discard a required artifact.
- **Improve the hero.** Compare armor, weapons and resistances before
  leaving useful equipment. Check curse status, equip only a safe upgrade,
  then verify AC and protections. Use enhance when a skill becomes ready.
- **Move toward the goal.** Pick a reachable waypoint and compare the
  resulting square, HP and resources. If attacks only trade HP for more
  summons, break contact. Vary the route or the starting inventory on a
  sibling. Resume travel once the obstacle is clear.

When an unfamiliar object matters, a result contradicts the plan, or two
attempts hit the same obstacle, **read the game source before retrying**.
Keep unrelated branches moving.

1. Capture the exact message, glyph, coordinate, inventory letter and
   relevant conditions. Look up the object by name with `strategy`.
2. Search `source` for a distinctive message fragment or C identifier.
   For example, search `nothing to brace`, then inspect `src/dokick.c`
   around line 1270. Follow the success and failure paths. Check related
   objects such as the weapon, gloves, terrain or a spell effect.
3. Predict one observable change. Checkpoint a safe position, vary one
   input on a disposable branch and verify the message, map and inventory.
   If the game disagrees, check the version and preconditions again.
4. Cite file and line briefly in the action reason. Record the outcome
   and share the verified rule with siblings. Keep item state local.
   If source is unavailable, state the uncertainty and test reversibly.

1. Keep the strongest viable path intact. Fork before a gamble, a level
   transition or a dangerous fight. Use different routes and timing on
   siblings. Replay the same commands only to reproduce a result.
2. Explore in parallel while one agent compares the screens. Resolve hunger,
   low HP, status effects and threats first. If a map stalls twice, inspect
   doors and walls, target a different passage or rewind. A rewind keeps
   shared discoveries but restores the earlier hero, equipment and turn.
3. Check the whole inventory at forks and turn boundaries. Protect reflection
   and get magic resistance. An identification in another branch tells you
   what an item looks like. It says nothing about who has it. Check the last
   prayer attempt before praying. Watch the experience level and AC.
4. Descend while prepared. At XL + 4 with AC above 3 or XL + 6 otherwise, favor experience and
   gear. At level 17 review defenses, water crossing and blindness options.
   At level 20 the agent takes over navigation. After the Quest a healthy
   XL 14 hero with AC −5 or better, both relics, worn reflection and magic
   resistance and a water crossing can descend one level at a time beyond
   that limit. Check terrain and supplies again on arrival. Revisit Sokoban or a useful
   earlier level when it offers a better route to missing equipment.
5. Complete the Quest for the Bell. Prepare for Medusa, the Castle and
   Gehennom. Gather the Candelabrum, seven candles and the Book. Check
   charges and curses. Perform the invocation, obtain the genuine Amulet
   in the Sanctum, then go up. Navigate the Planes and offer the Amulet on
   the correct high altar on Astral. Only the explicit ascension message
   counts as a win.

See Ascension kit, Quest, Medusa, Castle, The invocation, Astral Plane and
Other timelines below. The depth and HP thresholds are harness choices.

## Beginning the game

### Role choice

When: choosing the character, which `--role`, `--race` and `--alignment` set.

- The Valkyrie is the strongest role by consensus and has the highest win
  rate on nethack.alt.org, 1.70% of games from 2008 to 2017.
- A Valkyrie starts with a +1 long sword, a +0 dagger and a +3 small shield,
  cold resistance and, in 3.6.7, stealth. Speed comes at XL 7.
- A dwarf starts with 18 HP against a human's 16, has infravision, and finds
  most of the Gnomish Mines peaceful when lawful.
- Lawful matters: only a lawful character gets Excalibur from a fountain.
- The Valkyrie's guaranteed first sacrifice gift is Mjollnir, and her quest
  artifact is the Orb of Fate.
- The stats, the starting inventory, the object appearances and the dungeon's
  layout are drawn when the game starts; see Choosing the start.

Sources: [Role difficulty](https://nethackwiki.com/wiki/Role_difficulty),
[Valkyrie](https://nethackwiki.com/wiki/Valkyrie).

### Standard strategy

When: always; the order of the early and middle game.

- Priorities: magic resistance and reflection, poison resistance, Sokoban,
  the Mines and Minetown, then the pieces of the ascension kit.
- Look a monster up before fighting it. Retreat when HP falls below half,
  not when it is low.
- Never melee a floating eye: its passive paralysis kills. Use a ranged
  attack or leave it.
- Eat only fresh corpses of monsters killed in the last 50 turns, except
  lichens and lizards, which never rot. Kobolds are poisonous.
- `_` then `>` puts the cursor on the down stairs even under objects.

Source: [Standard strategy](https://nethackwiki.com/wiki/Standard_strategy).

### Why the character dies

When: reviewing a death, or before a risky move.

- Never explore Burdened or worse. At Stressed an average monster gets about
  two attacks for each move.
- Diagonal moves are as fast as orthogonal ones. Run with `G` or a capital
  direction instead of repeating a key.
- On Dlvl 1 a deadly trap always has a corpse on it; the chance falls by 25%
  a level, and from Dlvl 5 on there is none. "You hear rumbling in the
  distance" is a rolling boulder trap, d20 damage.
- A dead end hides a passage: search `s` about ten times. Every level has a
  way down; `#terrain` shows the bare map.
- Generated monsters grow with the average of XL and Dlvl: descending fast
  at a low XL is how characters die.
- Old corpses give food poisoning, fatal unless cured. Zombies and mummies
  leave old corpses.
- Never read, quaff or zap an unknown item for identification; see the item
  topics for the safe ways.

Source: [Why do I keep dying?](https://nethackwiki.com/wiki/Why_do_I_keep_dying%3F).

### Notetaking

When: after anything worth remembering across levels.

- `#overview` lists the levels visited with their altars, fountains, sinks,
  shops and temples, and `#annotate` names a level.
- Keep: the turn of the last prayer, Elbereth squares, stashes, Minetown's
  layout, levels with vaults, a pet left behind and when, intrinsics gained.
- The paths keep the keys, the screens and the status of every step;
  `paths show` and `paths progress` read them back.

Source: [Notetaking](https://nethackwiki.com/wiki/Notetaking).

## General tactics

### Movement

When: in a fight, in a crowd, or Burdened.

- In a corridor one monster reaches the hero at a time; in a room up to six.
  Fight a group from a corridor.
- Doorways cannot be passed diagonally, open doors included, by the hero or
  by monsters. Broken doors can.
- A bear trap is escaped about five times faster by moving diagonally.
- A tight diagonal gap needs 600 or less carried weight: "You are carrying
  too much to get through."
- `m` with a direction moves without picking up or fighting; `F` fights.
- "Really attack?" asks about a peaceful monster: the answer is no. The
  library always answers no.
- Jumping costs d25 nutrition.

Source: [Movement tactics](https://nethackwiki.com/wiki/Movement_tactics).

### Boulders

When: a boulder on the map, `` ` `` by default, or "With great effort, you
move the boulder." or "You try to move the boulder, but in vain."

- A boulder moves one square when pushed and cannot be pushed diagonally
  through a doorway, nor at all in Sokoban.
- The hero squeezes onto a boulder's square only with an empty inventory or
  600 below the carrying capacity.
- Force bolt, a wand of striking or applying a pick-axe breaks a boulder into
  rocks. A boulder fills a pit, a hole or a trap door, and a moat 9 times in
  10.
- A scroll of earth drops boulders around the hero: a boulder fort that only
  giants, xorns and ghosts pass.

Sources: [Boulder](https://nethackwiki.com/wiki/Boulder),
[Boulder fort](https://nethackwiki.com/wiki/Boulder_fort).

### Nutrition

When: Hungry, Weak or Fainting on the status line; "You are beginning to
feel hungry."; "You are beginning to feel weak."

- The hero starts at 900 nutrition and burns 1 a turn. Attacking burns a
  turn's worth more; rings, amulets, regeneration and conflict burn extra.
- Satiated 1000 and over, Hungry 50 to 149, Weak 0 to 49, Fainting below 0.
  Starvation comes at -100 minus 10 times Con, -280 at Con 18.
- Weak and worse are major trouble: prayer fixes them and sets nutrition to
  900, when prayer is safe.
- Eating while Satiated risks choking; never eat Satiated.
- A Valkyrie starts with one food ration. Lichen and lizard corpses never
  rot; carry them.

Sources: [Nutrition](https://nethackwiki.com/wiki/Nutrition),
[Starvation](https://nethackwiki.com/wiki/Starvation).

### Sickness

- **Healing potions.** For illness, choose blessed healing, non-cursed
  extra healing or non-cursed full healing. HP recovery alone does not
  prove a cure. Check that TermIll or FoodPois disappears.
- **Holy water.** A lawful dwarf can drink it to clear sickness in normal
  form. It harms chaotic heroes, undead and demons. Recheck form and
  alignment after polymorph or a helm change.
  [Water and healing, lines 643–680 and 993–1012](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/potion.c)
- **Unicorn horn.** A plain horn is a different item. A cursed unicorn
  horn can make things worse. Even a blessed horn can fix zero troubles,
  and the game shuffles multiple ailments. Confirm the cure immediately.
  If time is short use a reliable cure or rewind before exposure.
  [Horn behavior, lines 1910–2040](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/apply.c)

When: FoodPois or Ill on the status line; "Ulch - that meat was tainted!";
"You feel deathly sick."

- Food poisoning kills in 10 to 19 turns. Poison resistance does not help.
- A corpse taints between 60 and 174 turns after death, sooner when cursed.
- Other options include a suitable eucalyptus leaf or safe prayer
  outside Gehennom. Avoid spending a terminal countdown testing prayer.
- Illness from Demogorgon, Pestilence or a cursed unicorn horn is not cured
  by vomiting.

Source: [Sickness](https://nethackwiki.com/wiki/Sickness).

### Skills

When: "You feel more confident in your weapon skills." — enhance with
`enhance` and `menu="long sword"` for Excalibur. Check for "more skilled"
or "most skilled" in long sword. A cancelled menu spends no slot. Never
reuse a letter from another branch. Check inherited skills after a fork
if the original confidence message has scrolled away.

- A skill advances after 20, 80 and 180 successful uses to Basic, Skilled and
  Expert, and costs one, two and three slots. A slot comes with each XL.
- A Valkyrie reaches Expert in long sword, dagger, axe, two-handed sword,
  spear and bare hands, and Skilled in two-weapon combat and pick-axe.
- To hit and damage: Unskilled -4/-2, Basic 0/0, Skilled +2/+1, Expert
  +3/+2. Put the slots in the long sword first.

Sources: [Skill](https://nethackwiki.com/wiki/Skill),
[Enhance](https://nethackwiki.com/wiki/Enhance).

### Religion

When: low HP, Weak, food poisoning or another major trouble; an altar `_` on
the map; a temple priest.

- Prayer is safe when Luck is 0 or more, the god is not angry, the alignment
  record is not negative, and the prayer timeout is at most 200 with a major
  trouble, 100 with a minor one, 0 with none.
- The timeout starts at 300 and falls by 1 a turn; a successful prayer sets
  it to a new random value. Pray at most about once every 1000 turns. Being
  offered a wish adds 50 to 149.
- Major trouble: HP below 1/7 of the maximum or below 6, Weak from hunger,
  food poisoning, illness, stoning, sliming, strangling, lava.
- A successful prayer fixes the trouble, restores HP and makes the hero
  invulnerable while praying.
- "You feel that Odin is displeased." means the prayer was too soon but
  harmless; smiting means it was unsafe.
- Luck runs from -13 to +13 and times out by one point every 600 turns
  without a luckstone. The alignment record must be 20 or more to enter the
  Quest.
- A peaceful temple priest gives protection for a donation of 400 times XL,
  less than 600 times XL; see Protection racket.

Sources: [Religion](https://nethackwiki.com/wiki/Religion),
[Prayer](https://nethackwiki.com/wiki/Prayer).

### Sacrifice

When: standing on an altar with a fresh corpse, killed in the last 50 turns.

- `#offer` a corpse on a lawful altar. Its value is the monster's difficulty
  plus one.
- "You have a hopeful feeling." means the prayer timeout fell but is not
  zero; "You have a feeling of reconciliation." means it is zero and prayer is
  safe. "You glimpse a four-leaf clover at your feet." raised Luck.
- With timeout 0, a positive alignment record, XL 3 or more and Luck 0 or
  more, a sacrifice may give an artifact: the first is Mjollnir for a
  Valkyrie. "An object appears at your feet!"
- A cross-aligned altar outside a temple converts with chance (XL+2)/(XL+8),
  33% at XL 1 and 54% at XL 5. Failure costs Luck and can convert the hero.
- Never sacrifice a dwarf as a dwarf, a former pet, a white unicorn, on an
  unaligned altar outside Gehennom, or on another god's high altar. Never
  offer a cockatrice corpse without gloves.
- Grey and black unicorns on a lawful altar are good sacrifices.

Sources: [Sacrifice](https://nethackwiki.com/wiki/Sacrifice),
[Offer](https://nethackwiki.com/wiki/Offer).

### Curse status

When: unknown items in the inventory and an altar `_` on the map.

- Dropping an item on an altar, not blind, shows its status: "There is an
  amber flash as ... hits the altar." for blessed, "There is a black flash as
  ... hits the altar." for cursed, "... lands on the altar." for uncursed.
  Hallucinating, the flash's color is not to be trusted.
- A cursed worn or wielded item cannot be removed; a cursed wand may explode;
  a cursed spellbook can never be read.
- A pet does not step onto a cursed item, so items a pet walks over are not
  cursed.
- Holy water steps an item from cursed to uncursed to blessed. An uncursed
  scroll of remove curse uncurses what is worn and wielded, a blessed one the
  whole inventory.
- Never put on an unknown helm or amulet: a helm of opposite alignment and
  an amulet of strangulation are cursed 90% of the time.

Source: [Curse](https://nethackwiki.com/wiki/Curse).

### Pets

When: the kitten `f` at the start; a pet in a fight; "You feel worried about
your kitten."

- Walking into a pet swaps places 6 times in 7.
- A pet that is hungry for 500 turns starves: it is confused and loses HP,
  and has 250 turns to live.
- Pets do not attack a floating eye 9 times in 10 and avoid fights they would
  lose.
- Killing a pet costs 15 alignment and a point of Luck.
- A pet steals from shops when the hero stands at the door; see Stealing from
  shops.
- "You have a sad feeling for a moment, then it passes.": the pet died out
  of sight.

Source: [Pet](https://nethackwiki.com/wiki/Pet).

### Fountains

- **Long sword.** Check for a single non-artifact long sword, current
  lawful alignment and XL at least 5. Once Excalibur already exists,
  dipping a second sword cannot create another. Stop after success.
  [Fountain checks, lines 370–392](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/fountain.c)

When: a fountain `{` on the map.

- Excalibur: a lawful hero of XL 5 or more who dips a long sword in a
  fountain gets Excalibur 1 time in 6 in 3.6.7. The fountain always
  disappears on success; a failure can rust the sword. Excalibur adds d10
  damage and d5 to hit, drain resistance and searching.
- Never dip in Minetown: it angers the Watch without warning. The Oracle's
  level has four fountains.
- A wish: quaffing or dipping summons a water demon 1 time in 30, which
  grants a wish with chance (20 - Dlvl)/100 and is hostile otherwise. Over a
  fountain's life that is about 1.9% at Dlvl 1 and nothing at Dlvl 20.
- Other outcomes: water moccasins, a water nymph that steals, curses on the
  inventory. A fountain dries up 1 time in 3 after an effect.
- Do not quaff from fountains for their own sake.

Sources: [Fountain](https://nethackwiki.com/wiki/Fountain),
[Excalibur](https://nethackwiki.com/wiki/Excalibur).

### Thrones

- **Wish check.** Base Luck below zero can turn the wish result into
  a Luck increase. At base Luck of −5 or worse, even the best roll
  cannot pass. Recover Luck before spending a hunt there. Each sit
  can remove the throne, so verify it again after each restored try.
  [Throne checks, lines 163–204 and 283](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/sit.c)

When: a throne `\` on the map, in a throne room among its court.

- Sitting does nothing 2 times in 3. Otherwise one of 13 effects: a wish when
  Luck is not negative, genocide, identification, mapping, but also an
  electric shock of d30, lost attributes, summoned courtiers, blindness or
  confusion.
- With nonnegative base Luck, each valid sit has a 1 in 39 chance of
  a wish. Negative base Luck can reduce that chance. The throne can
  disappear even when nothing else happens.
- Clear threats and verify the throne. Move onto it and use `throne`.
  One action tries up to 89 sits by default (maximum 178). Each miss is rewound,
  including beneficial non-wish effects. All retries share one checkpoint.
  Stop on danger or a wish request and verify the inventory.
  Use a single ordinary `sit` to decide which non-wish outcomes to keep.
- At nonnegative base Luck, 89 independent attempts give about a 90% chance
  of a wish. Searches can change the random sequence but do not guarantee independent outcomes.

Source: [NetHack 3.6.7 sit.c](https://github.com/NetHack/NetHack/blob/NetHack-3.6.7_Released/src/sit.c#L154-L278).

Source: [Throne](https://nethackwiki.com/wiki/Throne).

### Sinks

When: a sink, `#` in 3.6.7 like a corridor; "You hear a slow drip." or "You
hear a gurgling noise."

- Dropping a ring into a sink identifies it by the message and loses it 19
  times in 20; searching and slow digestion come back. "The sink quivers
  upward for a moment." is levitation, "The sink looks as good as new." is
  regeneration, "You see the ring slide right down the drain!" is free
  action, "The sink vanishes." is teleportation; the wiki lists them all.
- Kicking a sink, from XL 5, can give a ring, a black pudding or a foocubus,
  each once per sink.
- Do not quaff from a sink: toxic waste polymorphs.

Source: [Sink](https://nethackwiki.com/wiki/Sink).

### Elbereth

When: a monster the hero cannot beat in melee; resting to heal.

- Engrave Elbereth with `E`, `-` for the fingers, in the dust. Most monsters
  will not melee a hero standing on it and flee from it.
- It does not stop humans and elves `@`, minotaurs, shopkeepers, guards,
  priests, the Riders, or peaceful and blind monsters, nor missiles, breath
  or spells. It does not work in Gehennom or the endgame.
- Attacking while standing on it erases it in 3.6. A dust engraving smudges
  as monsters flee from it; check it with `:`.
- Fingers spell it right about 73% of the time. A wand of fire or lightning
  burns a permanent one.

Source: [Elbereth](https://nethackwiki.com/wiki/Elbereth).

## Managing items

### Ascension kit

When: planning wishes and what to keep.

- Start saving Astral supplies after the Quest. With speed boots,
  reflection and magic resistance, prioritize a charged teleportation
  wand before leaving the dungeon. Identify promising wand appearances
  from shared discoveries. Verify possession and charges in this branch.
- Collect full or extra healing, conflict, free action, life saving,
  jumping and taming when available. Keep an emergency heal through the
  Planes if a safer route or a rewind can avoid spending it. A protection
  in the pack still needs to be worn to work. Check curses before swaps.
- When a monster falls, enter its square if safe. Look at the pile and
  pick up just the useful items. Watch for wands dropped under the body.
  On a crowded level, abandon a detour that brings a Rider into melee.

- Needed: magic resistance and reflection, free action, a way to cure
  sickness and stoning, speed, life saving, levitation for the planes.
- The Antithesis run wished for blessed +2 gray dragon scale mail, a blessed
  +2 shield of reflection, a blessed +2 Grayswandir, a blessed unicorn horn,
  blessed +2 speed boots, a blessed amulet of life saving and a blessed scroll
  of charging.
- The default wish list is `KIT` in `actions/library.py`: gray dragon scale mail, speed
  boots, life saving, a shield of reflection, a unicorn horn, gauntlets of
  power and charging. A lawful Valkyrie has Excalibur, so no weapon wish;
  gauntlets of power raise Strength to 25 for melee and for throwing Mjollnir.

Source: [Ascension kit](https://nethackwiki.com/wiki/Ascension_kit).

### Wishing

When: "For what do you wish?" — the library answers with the next item of
`KIT`; a throne, a fountain, a magic lamp, a smoky potion or a wand of
wishing.

- **Wand of wishing.** A newly generated wand normally has one to
  three charges. Check its own recharge count and charges. Drain it,
  then use a blessed scroll of charging once on a verified unrecharged
  wand for three charges. Recharging again explodes it. Charging a wand
  already at three can also destroy it. Try for the final wrested wish
  only after spending all usable charges, away from danger.
  [Wand creation, lines 1019–1026](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/mkobj.c)
  and [recharging, lines 478–524](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/read.c)
- Other opportunities include a blessed magic lamp, a smoky potion,
  a throne or a fountain's water demon. Verify an actual wish prompt.
- Syntax: count, then blessed, then fixed or greased, then +N, then the item:
  "blessed fixed greased +2 gray dragon scale mail". "fixed" makes any item
  erosion-proof. "scale" must be written: "gray dragon mail" is a scroll of
  mail.
- Enchantment +2 is granted 4 times in 5, +3 3 times in 5, +6 never.
  Stackables come as asked when the count is below a d6: ask for 2 or 3.
- With negative Luck, "blessed" comes cursed and enchantment above +2 turns
  negative. Wish with Luck 0 or more.
- Refused: the Amulet, the invocation items, the hero's own quest artifact,
  magic lamps, wands of wishing. Artifacts succeed less often the more exist.
  "nothing" wishes for nothing; Escape gives a random item.
- If charging is missing, consider wishing for two blessed scrolls of
  charging. Reserve the spare for a different item.

Source: [Wish](https://nethackwiki.com/wiki/Wish).

### Potions

When: potions in the inventory; deciding what to keep, dip or quaff.

- Keep: full healing, extra healing, healing for emergencies; holy water; a
  smoky potion for its djinni.
- Gain level: blessed or uncursed raises XL by one, "You feel more
  experienced."; blessed also leaves random experience within the new
  level. Cursed rises one dungeon level through the ceiling, "You rise up,
  through the ceiling!", the way out of Moloch's Sanctum and other
  no-teleport levels with the Amulet. It does nothing in Sokoban, the
  endgame, Fort Ludios and the top of the towers: "You have an uneasy
  feeling."
- Water is clear; dip a potion into a fountain to dilute it, then bless the
  water. Oil lights when applied.
- Do not quaff unknown potions except as a last resort.

Source: [Potion strategy](https://nethackwiki.com/wiki/Potion_strategy).

### Scrolls

When: scrolls in the inventory.

- Check current inventory letters first. For charging, use `read` with
  `item` set to the scroll and `target_item` to the wand. The scroll is
  consumed before you choose the target. Never recharge a previously
  recharged wand of wishing. Check the result before zapping again.
- For `dip`, give the object as `item` and potion as `target_item`. For
  `apply` with grease, give the can first and armor second.

- Enchant armor and enchant weapon, used at once; remove curse; teleportation
  to escape, cursed to change level; charging; genocide, blessed for a class.
- Never read while confused, never a cursed one.
- Dangerous to read unknown, by price: 100 holds fire and destroy armor, 200
  amnesia, 300 punishment. 20 is identify, 50 light, 60 enchant weapon, 80
  enchant armor or remove curse; see Price identification.

Source: [Scroll strategy](https://nethackwiki.com/wiki/Scroll_strategy).

### Wands

- At zero charges only one zap in 121 can wrest a final charge.
  After a zap fails with Nothing happens before a direction prompt,
  mark that wand spent on this path. Replace or recharge it. A sibling
  may have different charges. Reserve deliberate wrestling for wishing. Keep a charged digging wand for engulfment.
  [Charge check in zap.c](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/zap.c)

When: wands in the inventory.

- Engrave with an unknown wand to identify it by its message before zapping
  it.
- Keep: wishing, death, digging, fire and lightning for permanent Elbereth,
  teleportation, which works on monsters even on no-teleport levels,
  polymorph, cancellation, sleep, cold to freeze water.

Source: [Wand strategy](https://nethackwiki.com/wiki/Wand_strategy).

### Engrave-identification

When: an unidentified wand.

- First write something in the dust with the fingers, then `engrave` with
  the wand on the same square: several wands show themselves only on an
  engraving already there. The texts are the game's, `src/engrave.c`.
- Identified at once, the game says so: digging, "Gravel flies up from the
  floor.", or "You hear drilling!"; fire, "Flames fly from the wand.";
  lightning, "Lightning arcs from the wand.", which blinds.
- Told apart by their message: striking, "The wand unsuccessfully fights
  your attempt to write!"; slow monster, "The bugs on the floor slow down!";
  speed monster, "The bugs on the floor speed up!"; sleep or death, "The bugs
  on the floor stop moving!"; cold, "A few ice cubes drop from the wand.";
  magic missile, "The floor is riddled by bullet holes!"; polymorph, "The
  engraving now reads: ...".
- "The engraving on the floor vanishes!" is cancellation, make invisible or
  teleportation. Never put such a wand in a bag of holding until it is known:
  cancellation destroys the bag and its contents.
- Light, secret door detection, create monster, enlightenment and wishing
  act as if zapped and identify themselves; a wand of wishing asks for a
  wish.
- No message: opening, locking, probing, undead turning or nothing. Price
  them in a shop; see Price identification.
- Sleep and death share a message: their prices differ, 175 and 500.

Source: [Engrave-identification](https://nethackwiki.com/wiki/Engrave-identification).

### Rings

When: rings in the inventory.

- Essential: free action, levitation, conflict. Useful: slow digestion,
  regeneration, teleport control, protection, warning.
- Rings of teleportation, polymorph, hunger and aggravate monster are cursed
  90% of the time. Never wear an unknown 300 zorkmid ring: one is polymorph.
- Identify rings at a sink, by price, or with enlightenment.

Source: [Ring strategy](https://nethackwiki.com/wiki/Ring_strategy).

### Spellcasting

When: a spellbook found; the `+` and `Z` commands.

- A Valkyrie starts with no spells and casts badly in metal armor. A spell
  costs 5 power a level and twice that in nutrition.
- A cursed spellbook is never learned and a high-level book can paralyze or
  teleport: read only blessed books of low level.
- Spells are forgotten after 20,000 turns; casting a forgotten one confuses
  and stuns.

Sources: [Spellcasting](https://nethackwiki.com/wiki/Spellcasting),
[Illiterate](https://nethackwiki.com/wiki/Illiterate).

### Amnesia

When: "You have a sense of deja vu."; a mind flayer `h`.

- A scroll of amnesia forgets spells, maps and identifications. A mind
  flayer's tentacles do the same and drain skills.
- Never read unknown scrolls. A dwarf must not genocide the h class: it
  holds dwarves; genocide mind flayers by name instead.

Source: [Amnesia](https://nethackwiki.com/wiki/Amnesia).

### Stash

- **Bag of holding.** Keep other bags of holding, charged bags of
  tricks and charged wands of cancellation outside it. Direct insertion
  or one enclosing container guarantees an explosion. Deeper nesting
  still carries risk. Inspect containers before packing and leave
  unidentified bags and wands out. Never try to pack the real Amulet,
  Bell of Opening, Candelabrum or Book of the Dead. The game refuses.
  [Container checks, lines 2081–2102 and 2152–2161](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/pickup.c)

When: carrying more than needed.

- Stash near stairs, never on down stairs. A scroll of scare monster under a
  stash keeps most monsters off it; a boulder on it protects it.
- Nymphs carry off unguarded items. Sokoban's first level is a good stash.

Source: [Stash](https://nethackwiki.com/wiki/Stash).

## Using shops

### Price identification

When: an unidentified item in a shop; "Welcome to <name>'s <shop>!"

- Every price a shopkeeper names is recorded on the step, `prices`, from
  "... offers N gold pieces for your ...  Sell it?" when an item is dropped
  in the shop and "For you, ...; only N zorkmids for this ..." when one is
  picked up. Drop an item and answer no to learn its sell price for free.
- Sell offers are half the base price, a third for a sucker, and a quarter
  less at one shopkeeper in four. Buying adds a third to a quarter of
  unidentified items.
- Charisma sets the buying price: 11 to 15 pays the base, 18 pays 2/3.
- Scrolls: 20 identify, 50 light, 60 enchant weapon or blank, 80 enchant
  armor or remove curse, 100 eight kinds, 200 amnesia, create monster, earth,
  taming, 300 charging, genocide, punishment, stinking cloud.
- Potions: 100 includes healing and extra healing, 200 full healing, speed,
  levitation, polymorph, enlightenment, 300 gain level, gain ability,
  paralysis. Rings: 100, 150, 200, 300. Wands: 500 is wishing or death.

Source: [Price identification](https://nethackwiki.com/wiki/Price_identification).

### Credit cloning

When: a shop and gold to spare.

- Drop gold in a container in a shop for credit, let a pet carry it out, and
  repeat. It is slow and needs food.

Source: [Credit cloning](https://nethackwiki.com/wiki/Credit_cloning).

### Stealing from shops

When: tempted by a shop's items.

- Leaving with unpaid items summons the Keystone Kops; theft costs a lawful
  hero alignment. A pet carrying items out of the door is free.
- Never dig out of a shop with unpaid items and never kick a shop door.

Source: [Stealing from shops](https://nethackwiki.com/wiki/Stealing_from_shops).

### Level sounds

When: a message that starts "You hear", or "You suddenly realize it is
unnaturally quiet."

The game tells what the level holds by sound, a message now and then, never
while the hero is Deaf or underwater. Each is a room or a monster to find,
or to avoid. The texts are the game's own, `src/sounds.c` and `src/dig.c`:

- "crashing rock.": a monster tunnels through a wall, almost always a dwarf
  with a pick-axe or a mattock. A pick-axe is the best early tool; a
  mattock hits for d12. Mines dwarves are peaceful to a lawful dwarf, and
  killing a peaceful one costs alignment and Luck.
- "bubbling water.", "water falling on coins.": a fountain, for Excalibur.
- "a slow drip.", "a gurgling noise.": a sink, for identifying rings.
- "the tones of courtly conversation.", "a sceptre pounded in judgment.",
  "Someone shouts "Off with his head!"": a throne room, a throne with its
  court of monsters.
- "someone counting money.", "the footsteps of a guard on patrol.": a vault
  of gold behind rock, reached by digging, with a guard who asks a name.
  "someone searching." is the guard while the vault is empty.
- "a low buzzing.", "an angry drone.": a beehive, killer bees and royal
  jelly; the bees poison.
- "blades being honed.", "loud snoring.", "dice being thrown.": barracks of
  soldiers. Dangerous below XL 10.
- "a sound reminiscent of an elephant stepping on a peanut.", "a sound
  reminiscent of a seal barking.": a zoo, a room of sleeping monsters on
  gold.
- "someone cursing shoplifters.", "the chime of a cash register.": a shop
  out of sight.
- "someone praising", "someone beseeching", "an animal carcass being offered
  in sacrifice.", "a strident plea for donations.": a temple and its priest.
- "a strange wind.", "convulsive ravings.", "snoring snakes.": the Oracle's
  level, with four fountains.
- "mosquitoes!", "marsh gas!": a swamp.
- "a door open.": a monster opened a door. "a distant explosion.": a trap or
  a box exploded somewhere. "a C note squeak in the distance.", any note: a
  monster stepped on a squeaky board.
- "a monster behind the boulder.": the boulder will not move because a
  monster stands behind it; wait or go around.
- "You suddenly realize it is unnaturally quiet.": a graveyard, with undead.

### Special rooms

When: a message on entering a room; a temple's priest.

The game names a special room when the hero first enters it, `src/hack.c`
and `src/priest.c`:

- "You enter an opulent throne room!": a throne and its court of monsters.
- "Welcome to David's treasure zoo!": sleeping monsters on gold; wake few.
- "You enter a giant beehive!": killer bees, poisonous, and royal jelly.
- "You enter a disgusting nest!": a cockatrice nest, cockatrices and statues;
  leave unless stoning is handled. See Cockatrices and stoning.
- "You enter an anthole!": soldier ants or fire ants, fast and deadly early.
- "You enter a military barracks!": soldiers; "an abandoned barracks." is
  empty.
- "You enter a leprechaun hall!": leprechauns steal gold.
- "It looks rather muddy down here.": a swamp of eels and fungi.
- "Run away!  Run away!", "You have an uncanny feeling...": a graveyard,
  undead.
- "You're in Delphi" or "welcome to Delphi!": the Oracle.
- In a temple the priest speaks, then the hero feels its alignment: "You
  experience a strange sense of peace." is the hero's god's temple with a
  good record, safe to sacrifice and buy protection. "You have a forbidding
  feeling..." is another god's, or a record too low; "a strange forbidding
  feeling" is the hero's god's with a record too low.

### Lycanthropy

When: "You feel feverish." after a bite from a werecreature `@` or `d`/`r`.

- The hero carries lycanthropy and will turn into the creature at times,
  dropping armor and weapons.
- Cures: pray when safe, it is major trouble; eat a sprig of wolfsbane; quaff
  holy water. Eating a werecreature's corpse never helps.

Source: `src/mhitu.c` of NetHack 3.6.7.

### Corpses and intrinsics

When: a fresh corpse of a monster that grants a resistance; Hungry.

- Eating a corpse may grant one intrinsic from the monster's list, picked at
  random, with chance level/15 of the monster: a level 6 fire ant gives fire
  resistance 40% of the time.
- Fire: fire ants, red dragons, fire giants, hell hounds. Shock: electric
  eels, blue dragons, storm giants. Sleep: every elf, gelatinous cubes,
  orange dragons. Poison: killer bees, at (level+5)/20, nagas, molds.
  Disintegration: black dragons. Telepathy, always: a floating eye, killed
  at range, never in melee. A Valkyrie has cold resistance already.
- Teleportitis comes from leprechauns and nymphs; teleport control from
  tengu. Teleportitis without control is a nuisance.
- The game confirms an intrinsic gained, `src/eat.c`: fire resistance "You
  feel a momentary chill."; cold resistance "You feel full of hot air.";
  sleep resistance "You feel wide awake."; shock resistance "Your health
  currently feels amplified!"; poison resistance "You feel healthy.";
  disintegration resistance "You feel very firm."; teleportitis "You feel
  very jumpy."; teleport control "You feel in control of yourself.";
  telepathy "You feel a strange mental acuity.". Fire is the chill and cold
  the hot air, not the other way. No message means nothing was gained.
- Never eat: cockatrices, chickatrices or Medusa, which stone; a dwarf, as a
  dwarf, which loses Luck and gives aggravate monster; dogs and cats, which
  give aggravate monster; chameleons, which polymorph; the Riders.
- Poisonous corpses cost Strength and HP without poison resistance; acidic
  ones cost HP but cure stoning; violet fungi and yellow molds hallucinate;
  bats stun.
- Freshness still decides: see Standard strategy and Sickness. A corpse is
  safe to eat for about 50 turns.

Source: [Corpse](https://nethackwiki.com/wiki/Corpse).

### Cockatrices and stoning

- **Lizard corpse.** Keep one accessible. Eat immediately on delayed
  stoning and confirm Stone clears. A lichen corpse does not substitute.
  [Corpse effects, lines 708–711](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/eat.c)

When: a cockatrice or chickatrice `c` on the map; Stone on the status line;
"You are slowing down."

- Touching a cockatrice with bare hands, kicking it without boots, eating
  it or its eggs, or picking up its corpse without gloves stones the hero
  at once.
- Its touch can hiss, "You hear the cockatrice's hissing!", and start
  delayed stoning: "You are slowing down.", "Your limbs are stiffening.",
  "Your limbs have turned to stone.", "You have turned to stone.", then a
  statue. Five turns in all.
- Cures, at once: eat a lizard corpse or an acidic corpse, quaff a potion of
  acid, cast stone to flesh on the hero, pray if prayer is safe, or
  polymorph into a stoning-resistant form. Carry a lizard corpse always.
- Fight it with a weapon, wearing gloves, never bare-handed. Never fall into
  a pit or a hole wielding its corpse.
- A cockatrice corpse wielded with gloves stones what it hits: a strong
  weapon, and a dangerous one to carry.

Sources: [Cockatrice](https://nethackwiki.com/wiki/Cockatrice),
[Stoning](https://nethackwiki.com/wiki/Stoning).

### Mirrors

When: a mirror in the inventory; Medusa; a floating eye; a nymph.

- `apply` a mirror in a direction: most monsters that see it are frightened
  for a few turns 4 times in 5.
- Medusa sees her reflection and turns to stone; see Medusa. A floating eye
  can paralyze itself; an umber hulk is confused by its own gaze.
- A nymph admires itself and steals the mirror. Vampires and ghosts have no
  reflection.
- Breaking a mirror costs 2 Luck: never wield one as a weapon.

Source: [Mirror](https://nethackwiki.com/wiki/Mirror).

### Vlad

- Confirm the branch from the entrance message and ladder transitions.
  The middle and top floors have smaller dungeon numbers. Continue up.
- On the top floor check the central throne for Vlad. Recover the
  Candelabrum from his last square and verify inventory. Search the six
  side niches for candle chests. Check trapped chests before opening.
  Count seven candles, attach them and keep them unlit for the ritual.
  Return by the ladders once the inventory confirms the kit.

Source [Vlad’s Tower](https://nethackwiki.com/wiki/Vlad%27s_Tower).

### Lower Gehennom

- Keep the Bell and Orb accessible. Check fire resistance, hunger, speed,
  magic resistance, reflection and a means of escape at each safe stop.
  Record upstairs on the way down. Avoid prayer in Gehennom.
- Find the second upstairs 9–13 levels below the Castle. The heat and smoke
  disappear on entering Vlad's Tower. Climb two ladders despite the falling
  dungeon number. Search for secret doors. Digging and teleportation fail.
  Recover the Candelabrum from Vlad and collect seven candles from the
  top floor. Apply the candles to attach them. Verify the count and keep
  them unlit. Descend the ladders and stairs back to Gehennom.
- Locate the vibrating square before provoking the Wizard if possible.
  Record the route back. Reserve a charged digging wand or an uncursed pick-axe
  or mattock for the inner wall. Dig horizontally from above the moat
  while levitating. Resume interrupted digging instead of repeatedly
  zapping an empty wand. Verify the ladder underfoot before climbing.
  Search both fake towers in lower Gehennom for
  the portal to the real Wizard's Tower. Cross the moat safely. Climb its
  two ladders and recover the Book of the Dead (papyrus spellbook).
  Identify each floor by the portal or ladder transition on this branch.
  Verify its landing square before using any fixed route. If it differs,
  map the interior and search for hidden doors. Ignore stairs outside.
- Levitation alone is useful for crossing the moat and climbing up.
  Test removal once on known dry ground. If it fails, inspect inventory.
  With a cursed ring or boots, eat carried food and remove the curse
  on dry ground or rewind to before the curse. Keep a branch that can
  land. Restore levitation before crossing water and verify it is active.
  Land for floor pickup and descent. Verify the Book in inventory.
  After the first kill expect repeated harassment and theft. Return through
  the portal, check the ritual inventory and go directly to the square.
- After the Sanctum, keep the genuine Amulet in open inventory. Retrace the
  upstairs immediately. Autopickup is off. On safe ground inspect piles
  with look, then use pickup for replacement wands, charging, remove curse,
  healing, food and digging tools. Check the pickup menu and verify inventory.
  Land safely first if levitating. Leave excess weight and unknown corpses.
  When blocked without usable tools, send one sibling to nearby known supplies
  while others push for the stairs. Skip training and unrelated fights.
  Bypass summons, break line of sight or disable a blocker. Fight only
  to escape or defend the Amulet. If travel stalls, split branches between
  alternate waypoints and safe horizontal shortcuts. Rewind costly fights.
  Verify the floor after mysterious force and recheck the Amulet after
  theft. Use the surface stairs only after a fresh inventory check.

#### Prepare the escape before waking the Wizard

Map the stairs on the descent. Clear a short, walkable return route between
them. Keep a pick-axe for outer maze walls and spare digging charges for
emergencies. Reserve food, healing, remove curse and a way to move monsters.
Identify a wand of teleportation, a ring of conflict and a scroll of scare
monster when possible. Save a confirmed cursed potion of gain level to skip
a blocked lair. An ordinary potion raises experience instead. Consider blessed
genocide of liches before the climb if available.

#### Clear a lane on the Amulet run

- Bypass the crowd. Zap a charged teleportation wand along the blocked
  passage and immediately move through the gap. This can move monsters on
  no-teleport floors. Avoid zapping Riders. Use conflict when safe for
  allies and watch food consumption. On dry ground a dropped scroll of
  scare monster can give cover in Gehennom. Ranged spells can still hit.
- In Asmodeus's lair self-teleport fails. A cursed gain level can bypass
  the floor. Verify the landing because the mysterious force still applies.
  Elsewhere on a confirmed teleportable floor, an XL 12+ Valkyrie with
  teleportation can try `teleport` if fed and powered. Use `target` for
  the visible upstairs only with verified teleport control. Without control
  the destination is random. Allow for the Amulet blocking a jump. Inspect
  the landing and change tactics on failure. Level teleport is blocked.
- After invocation and confirmed Amulet pickup, a pursuing master lich
  or arch-lich may target the Book of the Dead. On one saved fork with a
  clear exit, drop the Book alone and step away so the lich can reach its
  square. Compare progress and HP with a sibling keeping it. Keep a known
  blessed Book for its potential to pacify undead. Never read a Book of
  unknown curse status for this purpose. Never sacrifice the Amulet or Orb.
  Rewind a failed diversion and skip recovering the discarded Book.

See [Asmodeus's lair](https://nethackwiki.com/wiki/Asmodeus%27_Lair),
[ascension kit](https://nethackwiki.com/wiki/Ascension_kit),
[teleportation](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/teleport.c)
and [covetous targeting](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/wizard.c).

#### Use the descent map on the return

On each floor check the remembered upstairs, witness path and suggested
route. Verify the staircase underfoot before climbing. A hole, trapdoor
or portal landing does not identify an upstairs. When two stairs lead up,
prefer the verified ordinary descent landing for the main route.

Follow clear dry squares. Stop at the first unseen square, changed door,
trap or moving blocker and reassess. Use the alternate lane when available.
If the terrain is disconnected, inspect the gap before choosing to open,
dig or cross it. If no stairs are recorded, scout an unexplored edge.
Share the new sighting by saving progress. After a forced displacement,
check the new depth and request a fresh route.

#### Split converging routes

Compare live squares and fortress stages across branches each turn.
Keep one direct attempt. Give siblings different lanes, lure a defender
away or change the timing. Verify each map and inventory independently.
When starts cluster at the blocked fortress, reserve two workers for
earlier armed carriers with verified removable levitation rings. Use
three after repeated blockages or further crowding. Prefer separate
source runs. With verified alternatives, limit a nearby unverified
start to one concurrent retry after two blocked tries or four recent
starts from that same parent. A failed test counts once per try and applies only to
that timeline. Keep comparing actual climbs and surviving equipment.

On the Amulet return, count fortress starts by floor and route stage,
including different saves from one run. Split a crowded approach across
other stages, independent runs and verified equipment when available.
Compare each worker's last settled turn even if siblings finish at
different times. Keep the healthiest pair. Save and replace excess
workers after two turns without a stage change, or one below half HP.
Give newly reached stages time to advance. Finish a worker's final
try when no replacement is available.

#### Catch damage and curses early

Stop at the first visible warning. Compare the current inventory, status
and messages with the step before the warning. Watch for malignant auras,
black glows, welding, theft, damaged armor, lost abilities, falling HP and
new conditions. A curse warning does not identify the affected item.
Check the equipment now. Do not spend a new level of progress finding out.

On an unpublished Amulet fork, test a worn levitation ring by trying to
remove its exact letter and rewinding the test. Verify the restored
screen. Lev alone proves only that the hero floats. Never assume a
blindfold refusal applies to a ring. Prefer a removable ring. If a new
curse blocks a previously removable ring, undo the triggering command
and vary the route or timing. If a test is inconclusive, avoid depending
on removal for food or stairs. Preserve the last safe entry.

After killing Juiblex, verify the illness is cured before crossing the
swamp. Resume from a healthy position after the kill when available.

#### Asmodeus on the return

Recognize the fixed downstairs chamber at (27,13) by its walls at
columns 20 and 30. Its walls resist digging. Doors can be chopped. While Hungry, use
direct commands instead of the advance task. Find safe food before
becoming Weak. A confirmed cursed potion of gain level can skip the
fortress. Check the new level after the mysterious force.

Keep Excalibur wielded through the approach. Walk around obstacles or
use a charged digging wand in the outer maze. If a digging tool welds,
rewind before wielding it when possible. Otherwise use remove curse
if available, bypass summons and close doors behind you. Collect portable
food on the approach. Eat safe food before becoming Weak. Check fresh
kills for safe corpses without fighting extra monsters for food.

The return stairs are in the far western maze, so treat the mapped route
to the upstairs as the objective. Use the known level map and travel to
the next safe waypoint along the western corridor. Do not spend batches
clearing rooms or repeatedly fighting a blocker that is not on the route.
When a monster blocks the next square, first test an adjacent open lane,
doorway, or corridor. On the non-teleport lair, use a wand of teleportation
on a blocking monster when available, or a wand of death or cold if it
blocks the only safe passage. Check charges and resistance before zapping.
The player cannot teleport away here. A covetous monster can teleport to
the upstairs, so when it appears there, keep moving toward that staircase
and stand on it to stop its healing and repeated warps. Preserve enough HP
for the final crossing. If two attempts make no westward progress, inspect
their maps and messages, read the relevant game source, then assign distinct
tested routes or zaps to the siblings.

In the outer maze, replan from the hero even if the east exit is no
longer visible. A short eastward detour can open a longer westward lane.
For example, on a matching southern route, turn north from (54,20), east
at (54,18), north at (56,18), then west at (56,16). If a single ordinary
maze wall separates two lanes, apply the pick repeatedly toward that wall
while healthy. Check the message after each interruption. Stop when the
wall opens, re-wield the sword and cross. Rewind if the pick welds.
At a blind end, go back to the last junction instead of fighting in place.
Keep a healthy crossing even if a later scout reaches farther at low HP.

If the leader has a welded digging tool, keep two attempts on the lead
route. When a healthy, fed Excalibur carrier is one floor below,
start up to four attempts there. Vary lanes and timing across siblings.
Compare actual climbs, HP, hunger and rewinds. Use `focus` to shift
future starts away from repeated failures or toward successful routes.
Use `adapt` for a specific alternative and reassess after its result.

If every eligible armed approach has cursed gloves and a levitation
ring in the pack, trace the latest run of confirmed curses back through
inventory checks. The first label bounds when we learned of the curse.
An earlier inventory without the label still requires a removal test.

Keep two fortress attempts and two swamp attempts. Send four workers
to recover ring access on healthy armed timelines, including siblings.
Use the local inventory letters. On safe ground take off the gloves,
check the pack, then put on the ring and verify both the worn ring
and Lev. Keep Excalibur wielded. While barehanded avoid touching corpses,
especially when blind. Once the ring is off on dry ground, restore
known safe gloves before handling corpses. Recheck after a
rewind or level change. If removal fails because the gloves were already
cursed, try another saved position. Give priority to verified levitation
and carry that progress back to the swamp.

Without that nearby carrier, try a fed Excalibur carrier within two levels. Each stalled
batch adds one recovery slot and one level of reach, up to four slots
within five levels. Start with the closest eligible carrier, then favor
food supplies and different starting floors. A higher dungeon floor
still takes priority when ranking the lead path.

1. From (21,12) search west for (20,12). Avoid the fire trap at (22,12).
2. Walk south to (19,16). From (18,16) search west for (17,16).
3. Go north along columns 15–16, then east to (18,10). Open north
   at (18,9). Bypass the pit at (19,8) along row 7. From (27,8)
   search east for (28,8).
4. Cross east to the hall door at (32,10). Open it if unlocked.
   If locked, apply a pick-axe toward the door. From (33,9) aim
   southwest (`b`), from (32,9) south (`j`), from (31,9) southeast
   (`n`). Check the inventory letter. With pick-axe `A` at (33,9),
   use `a A b`. Levitation allows horizontal chopping and prevents
   kicking the door open even when braced. After an interruption
   recheck HP, position and the door, then resume on the same target.
   Digging effort accumulates. Stop at breakthrough. Re-wield Excalibur
   if possible, clear any monster in the opening and enter from (32,9).
   A charged digging wand also works. Avoid repeated empty zaps.
   See NetHack 3.6.7 [digging](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/dig.c)
   and [kicking](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/dokick.c).
5. Cross the long hall east and open the door at (66,12).
6. From the east exit turn north or south through a connected passage.
   Trace the passages from the exit. A forced detour east can be progress.
   Follow the mapped bends, rechecking after each blocked step. Split
   siblings only at real junctions. Inspect warnings, items and boulders
   separately. If the path is blocked, try a different timing or dig.
   Dig only outer maze walls with a usable tool. A dry wand costs time.
7. Outside the hall, pass column 65 heading west. Backtrack around dead ends.
8. Pass column 50 outside the core. Bypass summons along the open lane.
9. Pass column 34 above or below the core. Stay outside its walls.
10. West of column 14, explore the far western strip north and south.
    The upstairs region in gehennom.des is at the left edge. Move onto
    the stairs and climb immediately. Verify the resulting floor.

See [Asmodeus's lair](https://nethackwiki.com/wiki/Asmodeus%27_lair)
and the [NetHack 3.6.7 map](https://github.com/NetHack/NetHack/blob/NetHack-3.6.7_Released/dat/gehennom.des#L424-L504).

#### Juiblex on the return

- In NetHack 3.6.7 the upstairs are on the east side, in columns 69–79.
  Ordinary teleportation fails. Confirm levitation or flight before crossing
  pools. Use four fast routes through the north, center, south and directly
  east. Bypass monsters and head for confirmed stairs as soon as possible.
- Use two expendable branches for the Juiblex Express. After Juiblex engulfs
  the hero, strike from inside with Excalibur. Below two thirds HP he can
  retreat toward the upstairs with the hero inside. Inspect the location.
  Treat a retreat as a clue until a branch sees the stairs. Rewind before
  the infection if there is no verified cure. Never preserve illness as a
  successful escape.
- On one combat branch with a cure, zap a charged digging wand from inside
  Juiblex. This forces expulsion and leaves him at 1 HP. Beware of being
  expelled into water. Cure illness immediately, finish him with a weapon
  and recheck for illness. Death magic and stoning fail. If the wand is
  empty or a cure is missing, evade instead.
- Use one supply branch. Prefer an earlier Amulet carrier via `adapt` if
  the swamp is blocking progress. Look for holy water for a lawful hero,
  blessed healing, non-cursed extra or full healing, or a non-cursed
  eucalyptus leaf. A non-cursed unicorn horn can help but may fail.
  A plain horn is a different item. Confirm that TermIll clears.

See [Juiblex Express](https://nethackwiki.com/wiki/Juiblex#Juiblex_Express),
[sickness cures](https://nethackwiki.com/wiki/Sickness#Curing) and the
[3.6.7 swamp layout](https://github.com/NetHack/NetHack/blob/NetHack-3.6.7_Released/dat/gehennom.des#L165-L224).

Sources include [Vlad's Tower](https://nethackwiki.com/wiki/Vlad%27s_Tower),
[Wizard's Tower](https://nethackwiki.com/wiki/Wizard%27s_Tower),
[levitation](https://nethackwiki.com/wiki/Levitation) and
[Book of the Dead](https://nethackwiki.com/wiki/Book_of_the_Dead).

### The invocation

- **Bell, Candelabrum and Book.** An empty Bell behaves like an ordinary
  bell. Preserve a charge for the vibrating square. Check all three
  artifacts for curses. Light seven attached candles, ring, and read
  the Book before five game turns have elapsed since ringing. Repeat
  the ring after a long interruption only if a charge remains. Check
  for the newly created stairs. Away from the ritual, only a blessed,
  charged Bell provides the normal area opening effect.
  [Bell behavior, lines 1017–1117](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/apply.c)
  and [invocation checks, lines 216–261](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/spell.c)

When: Gehennom's last levels; "You feel a strange vibration under your
feet."

- The invocation opens the way to Moloch's Sanctum, where the high priest
  carries the Amulet of Yendor. It needs three items, none cursed: the Bell
  of Opening, charged, from the quest nemesis; the Candelabrum of Invocation
  from Vlad's Tower; the Book of the Dead from the Wizard of Yendor.
- The Candelabrum needs 7 candles, attached by applying them while carrying
  it. Vlad's Tower always has candles; Izchak's shop in Minetown may sell
  them. A lit Candelabrum burns down: light it only on the square.
- The vibrating square is on the level above the Sanctum, found by walking
  onto it: "You feel a strange vibration under your feet." A confused scroll
  of gold detection or a crystal ball shows it.
- On the square, in order: apply the Candelabrum to light it, apply the
  Bell to ring it, then read the Book last. "The floor shakes violently
  under you!" and stairs down to the Sanctum appear.
- Confirm the Sanctum from the invocation, the descent and the arrival
  stairs at (65,17). If the landing differs, inspect the map first.
  The level blocks digging, magic mapping and ordinary teleportation.
  Keep light if useful, but the ritual no longer needs seven lit candles.
- Use task `sanctum` in stretches of up to 64 commands. From the stairs
  take the eastern hidden doors (66,14) and (63,12). Follow the south
  loop through (56,14) to (48,14). Cross the graveyard to (42,8).
  Search south at (37,8), then turn west from (37,10). Avoid long
  fights away from the passage. If blocked, vary the approach or try
  another saved position. Keep an earlier healthy branch.
- At the temple perimeter, keep arrivals with at least one third HP, no
  conditions and no hunger. Prefer the healthiest and keep a healthy
  courtyard approach running in parallel. Below half HP, recover first.
  Check inventory for healing. Disable pursuers and break line of sight.
  Only wait in cover, ten turns at a time, checking threats, hunger and HP.
  Rewind an ambush and change cover. Never pray in Gehennom. Save the
  recovered position at half HP before risking the entrance.
- Stop at the temple perimeter. The entrance varies. Look for a secret
  door on the walls from x16 to x24 and y8 to y13. Try a charged wand
  of secret door detection or the uncursed charged Bell from safe ground.
  Change sides if needed. Avoid walking along the fire traps.
- The high priest starts peaceful. Enter the temple and confirm hostility
  before engaging. Check the drop square, collect the genuine Amulet and
  verify inventory. Never sacrifice on Moloch's altar. Retrace the route
  to (65,17), checking for theft and avoiding unnecessary detours.

See [the 3.6.7 Sanctum layout](https://github.com/NetHack/NetHack/blob/NetHack-3.6.7_Released/dat/gehennom.des#L575-L701)
and [Moloch's Sanctum](https://nethackwiki.com/wiki/Moloch%27s_Sanctum).
- With the Amulet, going up the stairs in Gehennom sometimes sends the hero
  down instead: "A mysterious force momentarily surrounds you...". A cursed
  potion of gain level rises a level where stairs do not.

Sources: [Invocation ritual](https://nethackwiki.com/wiki/Invocation_ritual),
[Vibrating square](https://nethackwiki.com/wiki/Vibrating_square),
[Candelabrum of Invocation](https://nethackwiki.com/wiki/Candelabrum_of_Invocation),
[Moloch's Sanctum](https://nethackwiki.com/wiki/Moloch%27s_Sanctum).

## Advanced strategies

### Cancellation

- A wand of cancellation uncurses an item and sets it to +0, drains charges
  and blanks scrolls. It removes a monster's special attacks, Medusa's gaze
  included, but not the Riders'.
- Never zap it at the hero with valuables carried, nor put it in a bag of
  holding.

Source: [Cancellation](https://nethackwiki.com/wiki/Cancellation).

### Digging for victory

- With a pick-axe from the Mines and a tonal instrument for the drawbridge,
  digging down reaches the Castle, Dlvl 25 to 29, fast; the wand of wishing
  is there.
- Without magic resistance or reflection the Castle's soldiers and their
  wands kill. Engrave Elbereth on the Castle's up stairs.

Source: [Digging for victory](https://nethackwiki.com/wiki/Digging_for_victory).

### Gehennom mapping

- Gehennom is mazes. Mapping every other level is enough: arriving by stairs
  places the hero on the next level's matching stairs.
- Vlad's Tower is 9 to 13 levels below the Castle. Do not map the vibrating
  square's level expecting to reveal it. Detect traps and confirm the vibration on foot.

Source: [Gehennom mapping](https://nethackwiki.com/wiki/Gehennom_mapping).

### Genocide

When: reading a scroll of genocide, or a throne's genocide.

- Blessed removes a class, uncursed or a throne one species, cursed creates
  some instead.
- For a dwarf: blessed L, the liches, or ;, the sea monsters; never h, which
  kills a dwarf. Uncursed: mind flayers, then master mind flayers.
- Never genocide the hero's own race or role.

Source: [Genocide](https://nethackwiki.com/wiki/Genocide).

### Nurse dancing

- A nurse heals an unarmed, unarmored hero d7 a hit and sometimes raises the
  maximum HP. Do it on a no-teleport level.

Source: [Nurse dancing](https://nethackwiki.com/wiki/Nurse_dancing).

### Polymorph

- Magic resistance blocks unwanted polymorph. Without polymorph control,
  polymorph can fail with system shock, d30 damage, and a large form bursts
  body armor and cloaks.
- Dying in a polymorphed form returns the hero to her own form.

Source: [Polymorph](https://nethackwiki.com/wiki/Polymorph).

### Polypiling

- A wand of polymorph turns piles of items into other items of the same
  class: junk rings into useful ones, blank scrolls into scrolls.
- Never polypile in a shop or with valuables on the line.

Source: [Polypiling](https://nethackwiki.com/wiki/Polypiling).

### Protection racket

When: a peaceful temple priest, in Minetown, and gold.

- Donating 400 times XL, less than 600 times XL, gives a point of AC: 2 to 4
  points the first time, one a donation up to 9, rarely after. Cheapest at a
  low XL.

Source: [Protection racket](https://nethackwiki.com/wiki/Protection_racket).

### Drain for gain

- A 3.4.3 trick to gain maximum HP by losing levels; 3.6 fixed it. It still
  makes protection cheaper at XL 1.

Source: [Drain for gain](https://nethackwiki.com/wiki/Drain_for_gain).

### Teleportation

- Sokoban, the Castle, the Wizard's Tower and Vlad's Tower are no-teleport
  levels: "A mysterious force prevents you from teleporting!" Monsters can
  still be teleported there.
- A cursed scroll of teleportation changes level.
- "You feel a wrenching sensation." on a teleport trap: magic resistance,
  or the endgame, kept the hero in place.

Source: [Teleportation](https://nethackwiki.com/wiki/Teleportation).

## In extremis

### Die next turn

When: HP below 1/7 of the maximum or below 6 with a monster adjacent, or a
death the next turn otherwise.

In order:

1. Pray, when prayer is safe; see Religion.
2. Engrave Elbereth, against a monster that respects it.
3. Use an escape item: a scroll of teleportation, a wand of digging zapped
   down, a wand of teleportation at the monster.
4. Quaff a known healing potion.
5. Then the desperate ones: break a wand, read an unknown scroll, quaff an
   unknown potion, put on an unknown amulet, zap an unknown wand at the
   monster.

In a machine there is one more: go back. The path's earlier steps are on
the run; see Machine techniques.

Source: [Things To Do If You're Going to Die Next Turn](https://nethackwiki.com/wiki/Things_To_Do_If_You%27re_Going_to_Die_Next_Turn).

## The dungeon

### Gnomish Mines

When: Dlvl 2 to 4, the branch staircase down; the levels of gnomes `G` and
dwarves `h`.

- The Mines are 8 or 9 levels: filler levels, Minetown 3 to 5 levels in, and
  Mines' End with a luckstone. A lawful dwarf finds most gnomes and dwarves
  peaceful.
- Minetown has a temple, shops and fountains; never anger the Watch.
- The lower Mines have polymorph traps and trap doors: go after magic
  resistance.
- A dwarf with a pick-axe is the usual early source of one.
- The Mines are a dead end: Mines' End has no stairs down. The game is won
  down the main dungeon, so after Minetown, or Mines' End's luckstone, climb
  back to the branch level and take its other staircase down. A Dlvl reached
  in the Mines is not progress toward the Amulet.

Source: [Gnomish Mines](https://nethackwiki.com/wiki/Gnomish_Mines).

### Sokoban

When: the up stairs on the level below the Oracle, Dlvl 6 to 9.

- Four levels of boulder puzzles, going up. Boulders never move diagonally.
  Breaking or squeezing past boulders costs a point of Luck each.
- The prize at the top is a bag of holding or an amulet of reflection. The
  first level has two scrolls of earth to replace a lost boulder.

Source: [Sokoban](https://nethackwiki.com/wiki/Sokoban).

### Quest

- **Quest leader.** Current alignment and underlying alignment must
  match the original. Remove a temporary alignment-changing helm and
  check again. Level alone cannot fix a failed alignment check.
  [Quest purity, lines 142–169](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/quest.c)

- The quest leader admits a hero of XL 14 with an alignment record of 20 or
  more.
- Verify fire resistance before facing Lord Surtur. Prefer a dry route.
  Check that levitation is active before crossing lava, even with fire resistance.
- Lord Surtur takes extra damage from cold. Prefer magical cold, such as a
  charged wand of cold, when you have a clear shot.
- Recover the Orb of Fate and keep it in open inventory. While carried, it
  halves physical and spell damage. Stowing it in a bag loses that protection.
- Recover the Bell of Opening for the invocation. Confirm both items in
  inventory, then return to the Norn before leaving the Quest.

Sources include [Lord Surtur](https://nethackwiki.com/wiki/Lord_Surtur),
[the Orb of Fate](https://nethackwiki.com/wiki/The_Orb_of_Fate) and
[the Bell of Opening](https://nethackwiki.com/wiki/Bell_of_Opening).

### Medusa

- Medusa's level is Dlvl 21 to 28, 1 to 4 levels above the Castle, across
  water, and no-teleport. She waits asleep on the down stairs, in a room with
  the statue of Perseus.
- Her gaze turns the hero to stone, once a round, unless the hero has
  reflection, is blind, or is stoning-resistant. A blindfold or a towel
  makes the hero blind.
- `apply` a mirror toward her, not wield it: she sees her reflection and
  turns to stone, if she is not blind and can see the hero.
- Blind, she is not hard to kill with a weapon: AC 2, level 20.
- Perseus' statue holds a cursed +0 shield of reflection 3 times in 4 and
  levitation boots 1 time in 4, on three of the four maps.
- Cross with levitation, water walking, cold to freeze the water, boulders
  or a scroll of earth. Or dig down and come back up the stairs: they are in
  her room.
- Never eat her corpse: it stones.

Sources: [Medusa](https://nethackwiki.com/wiki/Medusa),
[Medusa's Island](https://nethackwiki.com/wiki/Medusa%27s_Island).

### Castle

- Confirm the Castle from the shared overview. It lies on Dlvl 25 to 29.
  Its depth is shared. Read each branch's map and inventory separately.
  There are no down stairs. Stop trying to dig through the floor.
- From the west maze, head east toward the middle row. Zap a charged wand
  of digging horizontally through the maze or apply a pick-axe on dry
  ground. Reequip Excalibur. The fortress walls resist digging.
- Keep clear of the drawbridge and gate when using opening, striking or
  the five-note passtune. Without a way to open it, verify levitation and
  circle the moat to the east door. Watch for eels and sharks. Keep
  levitating above the trap doors in the east corridor.
- From the atrium or throne room use task `castle` with limit 64. The
  agent assigns siblings to NW (12,6), NE (66,6), SW (12,18) and SE (66,18).
  The guest follows the galleries through (40,8) or (40,16). If approaching
  from the east, find the secret door at (46,12) first. Use object detection
  when available to target a tower directly. A confirmed chest takes priority
  for branches sharing that Castle arrival. A visit alone proves nothing.
- The locked chest in a corner tower holds the wand of wishing. Skip the
  chest behind the throne. A pile on burned Elbereth merits a close look.
  Land on confirmed dry floor, unlock or force the chest, loot it and
  check inventory. Record the tower in the action reason.
- Once equipped, identify a trap door in the east corridor with glance.
  End levitation on adjacent dry floor and enter the Valley of the Dead.

Sources include [NetHackWiki](https://nethackwiki.com/wiki/Castle) and the [NetHack 3.6.7 Castle map](https://github.com/NetHack/NetHack/blob/NetHack-3.6.7_Released/dat/castle.des).

### Elemental Planes

- Before leaving Dlvl 1, verify digging, levitation or flight, fire
  resistance, healing, speed and portal detection. Carry the genuine Amulet.
- **Earth.** The exit lies outside the southeast starting cave. Detect it
  first, then dig a direct route. Keep a spare digging tool. If depleted,
  check the minotaur for a wand of digging or the Elvenking for a pick-axe.
- **Air.** Put on levitation or fly immediately to control direction.
  The Fire portal is in the east strip (level columns 57–78). Cross in
  separate northern, central and southern lanes. Blank air is traversable.
  Dodge the Wizard and elementals using diagonal moves. Use short sequences
  of individual moves in tactical mode, single steps in danger. If engulfed,
  rewind before contact and change course. Sweep the eastern strip using
  the Portal detectors below. Do not wait for warmth at the west edge.
  If lightning blinds you, check control, HP, the hero cursor and the
  portal coordinates for this map. With levitation and a known target,
  keep moving by direction. Recheck position after each collision. If
  engulfed, escape or rewind and change the approach. Compare remaining
  distance after rewinds. Use `focus` to back productive crossings.
  Use `revise_strategy` to save a tested detour for the current region
  or a general tactic for Air. Retire it when the evidence changes.
  For a long straight or diagonal crossing, throw one spare arrow by
  hand opposite the desired direction while wielding a melee weapon.
  Without a matching launcher the arrow's range halves, increasing
  recoil. A dart or light tool may move you only one square. Check the
  flight path first. Never use recoil to enter a portal. Hurling
  leaves the hero unable to act after landing. Move normally for the
  final approach on every Plane. Rewind Orb theft immediately.
  [Throwing and recoil, lines 1209–1270](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/dothrow.c)
- **Fire.** Enter southeast. The exit is on dry land outside that corner.
  With a fit arrival, reserve one Air crossing, two trap scouts, two
  Wizard attempts and three crossing routes. Change the mix with focus
  when injuries make Fire untenable. Release scouts once the exit is known.
  - On a disposable scout apply a charged Orb of Fate with text `^`.
    The harness inspects the temporary trap map from opposite ends.
    Share only confirmed descriptions within the same saved layout.
    Rewind damage or theft. A new arrival must recheck the exit.
  - If an invisible caster follows, probe once. Zap a charged death wand
    at the confirmed Wizard or engage him with Excalibur. On the intercept
    branch alone try to wrest a last death ray. Stop on theft, change
    timing after a miss, and preserve a clean kill.
  - Spread out north, west and southwest. Levitate over lava, avoid
    poison clouds and vortices, and keep the real Amulet worn for clues.
    Use tactical `go` in clear lanes. Keep useful advances below half
    health. Rewind before lethal contact, theft or engulfment. Trust
    current kit reports until evidence of change. Cross as soon as the
    portal is verified.
  [Detection browser](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/detect.c)
  and [Plane of Fire](https://nethackwiki.com/wiki/Plane_of_Fire).
- **Water.** Below half health reserve one fork for healing, even
  after passing 40 HP. Test one wait, then alternate diagonal dodges
  (southeast and northwest, or northeast and southwest). Recheck the
  bubble after every command. Only step onto open air with an exit.
  If the Wizard calls “Destroy the thief, my pets!” rewind before the
  cast. Vary the preceding action or timing if several directions
  trigger the same summon. Avoid trading hits with water elementals.
  Allow minor hits until the next healing
  tick, up to five commands. Stop for theft, engulfment, harmful
  conditions or a loss over one quarter of starting HP (at most 8 HP).
  Keep net healing or improved cover and rewind a losing sequence.
  On a separate equipped branch, confirm the adjacent Wizard by sight
  or probing. Take manual control for a blocking boss. Keep attacking
  with Excalibur as long as the target is verified and the trade is
  survivable. A chugging sound can mean full healing. Keep pursuing.
  On Fire and Water, follow a unique adjacent moving warning 5 after
  probing. The number alone does not identify the Wizard. Ignore stale
  I markers and probe again after ambiguity. Clear an engulfing vortex
  and resume. Rewind a lethal exchange and change timing. Preserve a
  probable invisible kill separately from a named kill. Check XP,
  inventory and pursuit, then cross promptly before the Wizard returns.
  If repeated Water attempts fail, reserve earlier starts for a Fire
  interception, a post-kill crossing and a healthier Air approach.
  Vary arrival history. Keep three or four approaches to the Fire portal,
  two healthier Fire starts and a fresh Air crossing. Preserve the Orb
  and Amulet. Target 40+ HP entering Water. Two inspections suffice before
  acting. Avoid repeating an unchanged overview or trap scan.
  Below half HP prioritize recovery inside the moving bubble.
  Split escape attempts between open squares with room to dodge. Leave
  space around the hero, avoid eels and optional fights. Outside a
  recovery trial wait only under cover. Never repeat a failed prayer
  from the same state. Move east through connected air as health permits.
  Recompute the next step from the live bubble on every command. Ride
  the current bubble if there is no safe route. Near the center (columns
  35–44), send one scout to detect traps with the Orb and watch for
  Amulet warmth. Share trap sightings by Water arrival and game turn.
  Use recent sightings to choose a search direction. Check visible traps
  with glance and cross a verified portal promptly. Never follow a saved
  coordinate blindly or rely on levitation to prevent drowning.
- On static maps compare positive Amulet readings from the same saved
  arrival. Verify the portal with glance and step on it. Confirm the
  change of Plane. The game generates the next map on arrival.
  [Level regions and equipment](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/dat/endgame.des)

Sources include [elemental planes](https://nethackwiki.com/wiki/Elemental_Planes)
and [Plane of Water](https://nethackwiki.com/wiki/Plane_of_Water).

### Astral Plane

- Move ordinary monsters out of the lane with a teleportation wand.
  Check the entire line for Riders and their corpses first. Hitting one
  can bring the Rider next to you. A teleportation ring cannot clear
  blockers. Keep a confirmed teleportation wand for the inner gates.
- Use the result of a probe immediately. After an exact rewind the same
  probe gives the same evidence. Change the move or use an item. Recheck
  the target after the state changes.
- If all Astral routes lack teleportation, one spare worker can bring up
  a saved Amulet carrier with the wand. Keep other workers trying the
  current temples. A successful offer takes precedence over preparation.

- **Death, Famine and Pestilence.** Never eat their corpses. A death
  ray strengthens Death. Disintegration lets a Rider reform at full HP.
  Clear a lane to the correct altar instead of spending turns on those
  attacks. Riders can unlock doors. A closed door buys little shelter.
  [Death rays, lines 4130–4154](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/zap.c),
  [Rider corpses, lines 712–718](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/eat.c)
  and [door handling, lines 818–821](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/monmove.c)

- **High altar.** Offering consumes the genuine Amulet before the
  outcome is resolved. A different god's altar ends the run in escape.
  Moloch's altar is lethal. Recheck current alignment after any helm
  change when selecting a temple. Only a matching
  aligned high altar yields ascension.
  [Offering outcomes, lines 1518–1565](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/pray.c)

- **Astral routes.** Use the live map for the two lower hall variants.
  From the east spawn move northeast into row 16, then east to column 53.
  Clear the north gate at (53,14), then follow row 11 through the doors
  at columns 59 and 65 to (69,11). From the west use (25,14), then head
  west through (19,11) and (13,11) to (9,11). For the center cross the
  bottom hall to (39,20), then push north through rows 19, 13 and 10 to
  (39,7). Dig closed doors, never walls. Move into a cleared doorway
  immediately. Keep progress inside the gate when it costs some HP.
  [Astral layout](https://nethackwiki.com/wiki/Astral_Plane)
- Reserve the nearest surviving position on each approach even below
  one quarter HP. Send other workers from healthier saves. On unpublished
  Astral forks, the guest can spend up to 12 commands fighting and
  moving toward one waypoint. Enter doorways straight on. Hand locked
  doors, dangerous conditions and uncertain positions to the controller.
  Preserve each square gained. After a lethal exchange rewind to the
  closest viable entry and try a different first move. If the door leaves
  only one approach, change timing or equipment before trying it again.
- **Diagonal temple entry.** If a crowd blocks the straight approach,
  check whether the diagonal gate is still intact. An open door blocks
  diagonal movement and a digging ray passes through it. If the doorway
  is empty and you can survive the delay, close it from the diagonal.
  Confirm closure before spending a digging charge. If the door resists,
  reassess HP and nearby threats. Zap the closed door with a wand of
  digging, then step diagonally through the gap. While blind, check the
  new position or the shrine greeting. Skip the zap if the door is
  already gone. See [dig.c, lines 1505–1517](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/dig.c).
- Keep a second center approach from a healthy save after picking up a
  death wand. Count shots since pickup. A wand still in inventory may be
  empty. Keep a shot for Pestilence or Famine in a narrow doorway, or
  line up several vulnerable blockers. Avoid shield reflections and Death.
  If a ray reflects, change the target or use Excalibur. After a kill,
  inspect dropped wands when safe and land before pickup. A horn that
  produces nothing is no substitute for a confirmed source of healing.
- On Astral, remember every discarded approach from the restored entry.
  Checking inventory does not change the fight. Take an open side lane
  before attacking for the same gain. If two routes fail, use a verified
  item, change the timing from cover or rewind behind the bottleneck.
  Never repeat an unchanged lethal sequence. Give a new foothold one
  chance, then rotate stalled starts toward healthier approaches. Keep
  an immediate altar offer even at critical HP.
- If a peaceful priest blocks a doorway, decline the attack. With enough
  HP, wait once and check the lane again. Move straight through if open.
  Save a death ray for a dragon blocking the inner door. Check the line
  for friendly creatures, reflectors and Riders first. After the kill,
  cross the doorway immediately. If this fails, rewind before spending
  the charge and vary the timing. Treat altar alignment as evidence only
  for branches sharing the same first Astral arrival.
- If a newly opened lane exposes the hero to paralysis or Death, restore
  the position behind the closed door. Change the timing before opening,
  or step back to draw the blocker into the doorway. If a purple worm
  swallows you, zap a charged wand of digging from inside. Finish the
  wounded worm if it swallows you again. While blind, try the known
  square straight beyond a temple gate even if it appears blank.
- A blind hero can follow the known straight corridors between temple
  doors and the altar. Step diagonally around a priest inside the shrine,
  then return to the altar line.
- Split workers across west, middle and east temples. On an unpublished
  trial, offer the genuine Amulet immediately on reaching an untested
  high altar, even blind and levitating. No need to land or look.
  Keep an ascension. If a rival god accepts the gift, rewind to the
  entry immediately before the offer. Exclude that altar for this
  alignment on this Astral layout and try another temple. An interruption
  or refusal tells us nothing about alignment.
- Outside a disposable trial, verify with inventory then look. Land
  first if blind and floating. Require a current alignment match at
  the same square before offering the genuine Amulet alone.
- For a lawful hero a helm of opposite alignment switches to chaotic.
  It cannot solve a neutral altar. Find another altar in that case.
  Never teleport a Rider: it lands next to the hero.

Source: [Astral Plane](https://nethackwiki.com/wiki/Astral_Plane).

## Object behavior in NetHack 3.6.7

### Doors and digging tools

- **Ordinary door.** A plus sign alone does not establish a lock. Open
  from a cardinal square. When locked, use a key, lock pick or credit
  card. A wand of opening or knock unlocks but leaves the door closed
  and preserves any trap. Open separately. Striking or force bolt
  breaks a closed door and can detonate its trap. Check the opening.
  [Lock handling, lines 1010–1036](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/lock.c)
- **Boots and leverage.** Grounded kicks can break a locked door.
  Levitation always fails this check, even with a wall behind you.
  Stop trying the moment you see Lev. Do not remove levitation over water.
  [Kicking, lines 1270–1292](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/dokick.c)
- **Pick-axe or axe.** A closed door is a separate digging target from
  its walls. Apply horizontally or diagonally, including in Lev. Keep
  targeting the same door after interruptions. Effort must exceed 100.
  Rust reduces the gain and dwarves double accumulated effort on each
  productive swing. Never assume a fixed number of swings. Once broken,
  stop swinging even if a monster immediately hides the opening.
  [Digging, lines 143–172, 300–303, 363–428 and 1126–1160](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/dig.c)
- **Digging wand.** A horizontal ray can raze a door inside an
  undiggable complex. While swallowed by a non-whirly monster such as
  Juiblex, a digging ray instead expels you and leaves the monster at
  one HP. Check landing terrain and illness immediately. A vortex is
  an exception. [Digging rays, lines 1407–1418 and 1500–1522](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/dig.c)

### Equipment obstructions

- **Ring and gloves.** Inspect the refusal before blaming the ring.
  A welded weapon blocks the right hand, or both hands for a two-handed
  weapon. Cursed or slippery gloves also obstruct removal. Wait out
  slippery fingers safely. Uncurse welded gear or gloves and retest the
  exact ring on dry ground. A blocked removal alone leaves the ring's
  own curse status unresolved. [Removal order, lines 2285–2295 and 2330–2343](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/do_wear.c)
- **Curse wave.** A malignant aura can affect several inventory entries.
  Each successful hit removes a blessing or curses an uncursed item.
  A target can be selected more than once. Magic resistance and half
  spell damage together reduce the roll to one or two selections.
  Neither guarantees safety. Audit the actual branch before depending
  on a weapon swap, landing, or ritual. [Random curses, lines 332–382](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/sit.c)
- **Remove curse scroll.** Read while clear-headed. An uncursed scroll
  covers worn equipment including gloves and rings. A blessed one also
  reaches loose inventory. Confusion changes the effect. Verify by
  testing the previously blocked action. [Scroll effects, lines 1269–1348](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/read.c)

### Amulet movement

- **Stairs.** In Gehennom, ascending with the Amulet within the same
  dungeon outside the bottom four levels has a one-in-four mysterious
  force check. A trigger can relocate you on the same floor or send
  you deeper. Read the new floor and square before the next movement.
  On a rewind vary timing first. [Level changes, lines 1299–1324](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/do.c)
- **Teleportation and Orb of Fate.** The Amulet blocks ordinary level
  teleportation, including the Orb's invocation. On a teleportable
  floor, ordinary self-teleport can still fail one time in three while
  carrying the Amulet. A no-teleport floor blocks it outright. Change
  routes instead of burning charges there. [Orb invocation, lines 1516–1517](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/artifact.c)
  and [teleport checks, lines 493–510 and 792–796](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/teleport.c)
- **Gain level potion.** Only a cursed potion attempts to rise through
  the ceiling. An ordinary or blessed potion increases experience level.
  Rising is blocked in Sokoban, the endgame and inside the top of the
  Wizard's Tower. Verify the result before spending another potion.
  [Potion handling, lines 960–992](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/potion.c)
  and [ceiling checks, lines 1324–1336](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/dungeon.c)

### Portal detectors

- **Real Amulet.** Worn or wielded, it gets a one-in-fifteen check for
  a magic portal. Hot means within radius 3, very warm within 8,
  warm within 12. Silence proves nothing. Narrow the search from the
  last positive reading. Avoid sacrificing reflection or a needed weapon
  just to get hints. [Amulet sensing, lines 58–84](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/wizard.c)
- **Gold detection scroll.** Confusion or a cursed scroll switches the
  search to traps. Prefer a non-cursed scroll while confused. Record
  portal candidates before dismissing the map. Clear confusion before
  navigating dangerous terrain. [Detection switch, lines 1473–1476](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/read.c)
- **Crystal ball.** Apply with text `^` for traps. With Int 3 only
  three of twenty intelligence rolls pass. Try on a rewindable branch,
  note any detection, then change timing after a miss. An ordinary ball
  may explode on failure. The Orb of Fate cannot explode but can blind,
  confuse or cause hallucinations.
  Prefer the scroll if intelligence is low. Recheck a moving portal.
  [Crystal ball, lines 1100–1138 and 1215–1218](https://nethackwiki.com/wiki/Source:NetHack_3.6.7/src/detect.c)

## Machine techniques

### Choosing the start

- NetHack seeds its random numbers from `/dev/urandom` when it starts, and
  that seed draws the stats, the inventory, the object appearances and the
  dungeon's layout.
- `./run.py new --starts 20` forks the boot checkpoint, taken before the game
  starts, with 20 RNG seeds, and keeps the start with the best progress:
  Strength and maximum HP, and the fountains and thrones on the first level.

### Choosing the next level

- NetHack reseeds from `/dev/urandom` when it creates or loads a level. A
  branch forked before going down with another RNG seed arrives on another
  level.
- The Antithesis run did the same: it "controls `/dev/urandom`" and draws new
  entropy before each new level.

### Doomed paths

When: "You have a sudden sense of a new direction."; the quest leader's
refusal for the last time; "You are banished from".

- NetHack never checks whether the game can still be won. Its levels are
  joined so that every room is reachable, usually, and a few known traps are
  patched case by case, such as a quest artifact thrown at the leader.
- After a conversion the quest leader banishes the hero. A banishment, or a
  7th refusal for an alignment record too low, removes the quest portal, and
  with it the Bell of Opening that the invocation needs. The game goes on;
  it cannot be won.
- The library names these screens, `Screen.doom()`, and a doomed step counts
  as dead: play stops there, and the pool keeps the best part of the path
  from before the doom.
- Keep the alignment record positive and never sacrifice on a cross-aligned
  altar with a negative record; see Religion and Sacrifice.

Sources: `src/attrib.c`, `src/quest.c` and `dat/quest.txt` of NetHack 3.6.7.

### Other timelines

- A sit on a throne grants a wish 1 time in 39, "but we can throw those other
  38 timelines out", as the Antithesis post puts it. The roll comes from the
  game's random numbers within the level, so another RNG seed does not change
  it. Save one checkpoint before the first sit. Return there after each
  miss and search for 1, 2, 3, … turns before sitting again. Stop if a
  search fails to advance beyond the previous attempt. Wall-clock waiting
  does not advance the gameplay generator. A new draw can give the same result.
- A death is a step of a path. The pool keeps the best part of a path before
  it, and a branch from there plays on.

Source: [Beating the frontier on NetHack](https://antithesis.com/blog/2026/nethack/).
