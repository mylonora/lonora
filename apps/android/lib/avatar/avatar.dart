/// Lonora agent avatar: the Glass Bloub ball, its widgets and the studio catalogue.
library;

export 'src/avatar_colors.dart'
    show
        AvatarColor,
        avatarPalette,
        defaultAvatarColor,
        avatarHexColor,
        resolveAvatarColor,
        identityHash;
export 'src/avatar_faces.dart'
    show
        AvatarFace,
        avatarFaces,
        avatarFaceFor,
        avatarIsArabic,
        resolveAvatarFace;
export 'src/avatar_state.dart'
    show
        LonoraAvatarState,
        AvatarVoice,
        avatarStateFor,
        activityPhaseAvatar,
        liveAvatarState;
export 'src/avatar_studio.dart' show AvatarStudioGrid;
export 'src/group_avatar.dart'
    show LonoraGroupAvatar, LonoraGroupAvatarLayout, LonoraAvatarMember;
export 'src/lonora_avatar.dart' show LonoraAvatar, AvatarMotionScope;
