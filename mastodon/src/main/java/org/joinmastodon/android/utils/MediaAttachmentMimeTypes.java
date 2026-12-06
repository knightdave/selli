package org.joinmastodon.android.utils;

import org.joinmastodon.android.model.Instance;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;

/**
 * How the composer reads {@code configuration.media_attachments.supported_mime_types}: the one interpretation
 * behind the system file picker, keyboard image insertion and the check of every file that is attached.
 *
 * <p>A server can declare its media types without naming any. Pleroma, for example, declares only the generic
 * {@code application/octet-stream}. Such a list, like a missing or empty one, cannot be compared with the real
 * type of a file (a JPEG is {@code image/jpeg}), so it is treated as no declaration: the composer uses its
 * defaults and leaves the decision to the server. A list that names any other type is used as is.
 */
public final class MediaAttachmentMimeTypes{
	/** The generic type of arbitrary binary data. */
	private static final String GENERIC_MIME_TYPE="application/octet-stream";
	/** Offered by the system file picker when the server declares no usable list. */
	private static final String[] DEFAULT_PICKER_MIME_TYPES={"image/*", "video/*"};
	/** Accepted from keyboards when the server declares no usable list. */
	private static final String[] DEFAULT_KEYBOARD_MIME_TYPES={"image/jpeg", "image/gif", "image/png", "video/mp4"};

	private MediaAttachmentMimeTypes(){}

	/**
	 * @return the media types the server declares, or {@code null} if it declares none that a file can be checked
	 * against: no media configuration, no list, an empty list, or only {@code application/octet-stream}
	 */
	@Nullable
	public static List<String> getDeclaredMimeTypes(@Nullable Instance instance){
		if(instance==null || instance.configuration==null || instance.configuration.mediaAttachments==null)
			return null;
		List<String> supported=instance.configuration.mediaAttachments.supportedMimeTypes;
		if(supported==null)
			return null;
		List<String> declared=new ArrayList<>(supported.size());
		boolean onlyGeneric=true;
		for(String type:supported){
			if(isBlank(type))
				continue;
			declared.add(type);
			if(!GENERIC_MIME_TYPE.equalsIgnoreCase(type.trim()))
				onlyGeneric=false;
		}
		return declared.isEmpty() || onlyGeneric ? null : Collections.unmodifiableList(declared);
	}

	/**
	 * Whether a file of this type may be attached. With a usable declaration the type must be in it; without one,
	 * any type may, as the server decides. A file whose type is unknown never may: it could not be uploaded.
	 *
	 * @param mimeType the type the content provider reports for the file
	 */
	public static boolean isAllowed(@Nullable Instance instance, @Nullable String mimeType){
		if(isBlank(mimeType))
			return false;
		List<String> declared=getDeclaredMimeTypes(instance);
		// Exact and case-sensitive, as before this class: only the generic placeholder is recognized loosely.
		return declared==null || declared.contains(mimeType);
	}

	/**
	 * @return the types to offer in the system file picker ({@link android.content.Intent#EXTRA_MIME_TYPES})
	 */
	@NonNull
	public static String[] getPickerMimeTypes(@Nullable Instance instance){
		List<String> declared=getDeclaredMimeTypes(instance);
		return declared!=null ? declared.toArray(new String[0]) : DEFAULT_PICKER_MIME_TYPES.clone();
	}

	/**
	 * @return the types keyboards may insert ({@link android.view.inputmethod.EditorInfo#contentMimeTypes})
	 */
	@NonNull
	public static String[] getKeyboardMimeTypes(@Nullable Instance instance){
		List<String> declared=getDeclaredMimeTypes(instance);
		return declared!=null ? declared.toArray(new String[0]) : DEFAULT_KEYBOARD_MIME_TYPES.clone();
	}

	private static boolean isBlank(@Nullable String s){
		return s==null || s.trim().isEmpty();
	}
}
