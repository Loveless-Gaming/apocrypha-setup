"""Skyrim SE constants used by the decoders."""

AV = {0: "Aggression", 1: "Confidence", 2: "Energy", 3: "Morality", 4: "Mood", 5: "Assistance", 6: "One-handed", 7: "Two-handed",
      8: "Archery", 9: "Block", 10: "Smithing", 11: "Heavy Armor", 12: "Light Armor", 13: "Pickpocket", 14: "Lockpicking",
      15: "Sneak", 16: "Alchemy", 17: "Speech", 18: "Alteration", 19: "Conjuration", 20: "Destruction", 21: "Illusion",
      22: "Restoration", 23: "Enchanting", 24: "Health", 25: "Magicka", 26: "Stamina", 27: "Heal Rate", 28: "Magicka Rate",
      29: "Stamina Rate", 30: "Speed", 31: "Inventory Weight", 32: "Carry Weight", 33: "Critical Chance", 34: "Melee Damage",
      35: "Unarmed Damage", 36: "Mass", 37: "Voice Points", 38: "Voice Rate", 39: "Damage Resist", 40: "Poison Resist",
      41: "Resist Fire", 42: "Resist Shock", 43: "Resist Frost", 44: "Resist Magic", 45: "Resist Disease"}

SCHOOLS = {18: "Alteration", 19: "Conjuration", 20: "Destruction", 21: "Illusion", 22: "Restoration"}
LEVELS = [(100, "Master"), (75, "Expert"), (50, "Adept"), (25, "Apprentice"), (0, "Novice")]
CAST = {0: "Constant", 1: "Fire and forget", 2: "Concentration", 3: "Scroll"}
DELIVERY = {0: "Self", 1: "Touch", 2: "Aimed", 3: "Target actor", 4: "Target location"}
SPELL_TYPE = {0: "Spell", 1: "Disease", 2: "Greater power", 3: "Lesser power", 4: "Ability", 5: "Poison", 6: "Addition", 7: "Voice"}

WEAP_ANIM = {0: "Hand to hand", 1: "One-handed sword", 2: "Dagger", 3: "War axe", 4: "Mace", 5: "Greatsword", 6: "Battleaxe",
             7: "Bow", 8: "Staff", 9: "Crossbow"}
WEAP_KW_TYPE = [("WeapTypeWarhammer", "Warhammer"), ("WeapTypeBattleaxe", "Battleaxe"), ("WeapTypeGreatsword", "Greatsword"),
                ("WeapTypeSword", "Sword"), ("WeapTypeWarAxe", "War axe"), ("WeapTypeMace", "Mace"), ("WeapTypeDagger", "Dagger"),
                ("WeapTypeBow", "Bow"), ("WeapTypeStaff", "Staff")]
ANIM_TYPE = {0: "Unarmed", 1: "Sword", 2: "Dagger", 3: "War axe", 4: "Mace", 5: "Greatsword", 6: "Battleaxe", 7: "Bow",
             8: "Staff", 9: "Crossbow"}

ARMOR_TYPE = {0: "Light", 1: "Heavy", 2: "Clothing"}
SLOTS = {0: "Head", 1: "Hair", 2: "Body", 3: "Hands", 4: "Forearms", 5: "Amulet", 6: "Ring", 7: "Feet", 8: "Calves", 9: "Shield",
         10: "Tail", 11: "Long hair", 12: "Circlet", 13: "Ears"}

# CTDA function indexes worth naming
FUNCS = {14: "GetActorValue", 47: "GetItemCount", 58: "GetStage", 59: "GetStageDone", 69: "GetIsRace", 72: "GetIsID",
         74: "GetGlobalValue", 80: "GetLevel", 214: "HasMagicEffect", 224: "GetVMQuestVariable", 277: "GetBaseActorValue",
         448: "HasPerk", 543: "GetQuestCompleted", 560: "HasKeyword", 576: "WornHasKeyword", 595: "GetIsEditorLocation",
         675: "EPTemperingItemIsEnchanted", 691: "EPTemperingItemHasKeyword", 716: "EPMagic_SpellHasKeyword", 182: "GetEquipped",
         223: "IsSpellTarget", 378: "HasShout"}
OPS = {0: "==", 1: "!=", 2: ">", 3: ">=", 4: "<", 5: "<="}

WORKBENCH = {"CraftingSmithingForge": "Forge", "CraftingSmithingSkyforge": "Skyforge", "CraftingSmithingSharpeningWheel": "Grindstone (temper)",
             "CraftingSmithingArmorTable": "Workbench (temper)", "CraftingSmelter": "Smelter", "CraftingTanningRack": "Tanning rack",
             "CraftingCookpot": "Cooking pot", "BYOHCraftingOven": "Oven", "CraftingDisabled": "Disabled", "isCookingSpit": "Cooking spit",
             "DLC1CraftingBloodChalice": "Blood chalice", "DLC2StaffEnchanter": "Staff enchanter", "BYOHCraftingAnvil": "Anvil",
             "CraftingSmithingWorkbench": "Workbench"}
TEMPER = ("CraftingSmithingSharpeningWheel", "CraftingSmithingArmorTable")


def spell_level(skill):
    for lv, name in LEVELS:
        if skill >= lv:
            return name
    return "Novice"
